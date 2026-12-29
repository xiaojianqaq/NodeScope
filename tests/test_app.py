"""Exercise the assembled application without a subscription, external tools or a GUI."""

import io
import json
import os
import subprocess
import sys
import threading
import unittest
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from test_data import node

from nodescope import __version__
from nodescope import cli, wiring
from nodescope.components import registry
from nodescope.core.controller import ScanController
from nodescope.core.models import Problem, Profile, row
from nodescope.core.options import options
from nodescope.core.scheduler import scan
from nodescope.desktop.bridge import Bridge
from nodescope.paths import component_home, data_home
from nodescope.platforms.process import child_environment
from nodescope.reporting import page


def completed(profile, n, interface, opts, stop):
    return dict(
        row(n),
        state="done",
        stacks={
            "4": {
                "strict": True,
                "samples": [],
                "checks": [{"name": "ChatGPT", "region": "JP", "status": "Yes", "kind": "Region"}],
            }
        },
    )


class ApplicationTests(unittest.TestCase):
    def setUp(self):
        self.temp = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.enterContext(
            patch.dict(
                os.environ, {"NODESCOPE_DATA_DIR": str(self.temp), "NODESCOPE_COMPONENT_DIR": ""}
            )
        )
        self.profile = Profile(
            self.temp, self.temp / "unused", [node(1), node(2)], 0, [], False, {}
        )
        self.services = replace(
            wiring.default_services(),
            load_profile=lambda: self.profile,
            probe_node=completed,
            physical_interface=lambda: "",
            ensure_component=Mock(return_value=self.temp),
            diagnose=Mock(return_value="synthetic"),
        )
        self.out = self.temp / "reports"

    def test_runtime_paths_and_no_implicit_directory_creation(self):
        self.assertEqual(data_home(), self.temp)
        self.assertTrue(component_home().is_relative_to(self.temp / "components"))
        self.assertFalse(component_home().exists())
        with patch.dict(os.environ, {"NODESCOPE_DATA_DIR": "."}):
            with self.assertRaises(Problem):
                data_home()

    def test_headless_uses_packaged_assets_without_webview(self):
        code = "import sys; from nodescope.cli import main; from nodescope.reporting import page; assert 'webview' not in sys.modules; print(len(page()))"
        result = subprocess.run(
            [sys.executable, "-c", code], capture_output=True, text=True, check=True, timeout=15
        )
        self.assertGreater(int(result.stdout), 10000)
        for marker in ("/*MODEL*/", "/*STYLE*/", "/*APP*/", "/*VERSION*/"):
            self.assertNotIn(marker, page())
        self.assertIn(__version__, page())

    def test_doctor_never_loads_profile_and_reports_missing_primary(self):
        with (
            patch.object(wiring, "load_profile", side_effect=AssertionError("real profile")),
            patch.object(registry, "urlopen", side_effect=AssertionError("network")),
            redirect_stdout(io.StringIO()),
        ):
            self.assertEqual(cli.main(["--doctor"]), 1)
            self.assertFalse(component_home().exists())

    def test_cli_selected_round_and_minimal_fields(self):
        with (
            patch.object(wiring, "default_services", return_value=self.services),
            redirect_stdout(io.StringIO()),
        ):
            self.assertEqual(
                cli.main(["--scan", "--ids", "2", "--sites", "OpenAI", "--family", "4"]), 0
            )
        self.services.ensure_component.assert_called_once_with("UnlockTests")
        self.assertEqual({p.suffix for p in self.out.iterdir()}, {".json", ".txt", ".csv", ".html"})
        report = json.loads(next(self.out.glob("*.json")).read_text("utf8"))
        self.assertEqual([n["id"] for n in report["rows"]], [2])
        self.assertEqual(report["options"]["sites"], ["OpenAI"])
        for p in self.out.iterdir():
            self.assertNotIn(b"xxxx-credential", p.read_bytes())

    def test_cli_echo_only_never_needs_a_component(self):
        with (
            patch.object(wiring, "default_services", return_value=self.services),
            redirect_stdout(io.StringIO()),
        ):
            self.assertEqual(cli.main(["--scan", "--echo-only", "--workers", "2"]), 0)
        self.services.ensure_component.assert_not_called()

    def test_local_requires_no_subscription(self):
        services = replace(
            self.services, load_profile=Mock(side_effect=AssertionError("profile access"))
        )
        with (
            patch.object(wiring, "default_services", return_value=services),
            redirect_stdout(io.StringIO()),
        ):
            self.assertEqual(cli.main(["--scan", "--local", "securityCheck"]), 0)
        services.load_profile.assert_not_called()
        services.ensure_component.assert_called_once_with("securityCheck")
        report = json.loads(next(self.out.glob("*.json")).read_text("utf8"))
        self.assertEqual(report["rows"], [])
        self.assertEqual(report["local"], {"securityCheck": "synthetic"})

    def test_invalid_selection_never_starts_a_probe(self):
        session = ScanController(self.services, self.out)
        for ids in ([3], [True], [-1], [1, 7]):
            self.assertTrue(session.start("selected", ids, {"sites": []}))
        self.assertFalse(self.out.exists())

    def test_fail_closed_on_ambiguous_tun(self):
        self.profile.tun = True
        with self.assertRaisesRegex(Problem, "TUN"):
            scan(
                self.services,
                self.profile,
                self.profile.nodes,
                options({}),
                threading.Event(),
                Mock(),
                Mock(),
            )

    def test_desktop_exports_only_the_current_round(self):
        session = ScanController(self.services, self.out)
        bridge = Bridge(session)
        self.assertEqual(len(bridge.refresh()["rows"]), 2)
        self.assertFalse(bridge.start("selected", [2], {"sites": ["OpenAI"]}))
        self.assertEqual(session.wait(5)["phase"], "done")
        saved = session.snapshot()
        self.assertEqual(len(saved["rows"]), 1)
        saved["rows"][0]["name"] = "altered"
        self.assertNotEqual(session.snapshot()["rows"][0]["name"], "altered")
        self.assertIsNone(bridge.state(bridge.state()["version"]))
        self.assertIn("请选择", bridge.install_selected(["../private"]))

    def test_cli_rejects_inconsistent_options(self):
        with redirect_stderr(io.StringIO()):
            for args in (
                ["--source", "."],
                ["--live"],
                ["--scan", "--live", "--ids", "1"],
                ["--scan", "--workers", "9"],
            ):
                with self.assertRaises(SystemExit):
                    cli.main(args)

    def test_process_environment_never_inherits_proxy_or_tokens(self):
        keys = [
            "UNLOCKTESTS_FOO",
            "HTTPS_PROXY",
            "ALL_PROXY",
            "MIHOMO_X",
            "CLASH_X",
            "NODESCOPE_CORE",
            "GITHUB_TOKEN",
            "SSLKEYLOGFILE",
        ]
        with patch.dict(os.environ, dict.fromkeys(keys, "fake")):
            self.assertFalse(set(child_environment()) & set(keys))

    def test_failed_writer_does_not_claim_success(self):
        services = replace(
            self.services, save_reports=Mock(side_effect=OSError("unsafe private material"))
        )
        session = ScanController(services, self.out)
        self.assertEqual(session.start("all", [], {"sites": []}), "")
        result = session.wait(5)
        self.assertEqual(result["phase"], "error")
        self.assertNotIn("unsafe private material", str(result))
        self.assertEqual(result["count"], 2)
