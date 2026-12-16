"""Portable hosts and the authenticated local UI. No real profile or external network."""

import http.client
import json
import os
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from nodescope.components import registry
from nodescope.core.models import Problem
from nodescope.desktop.web import LocalUI
from nodescope.platforms import linux, macos, unix
from nodescope.platforms.process import execute
from nodescope.providers import clash_verge
from nodescope.reporting import page


class PlatformTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, {}))
        for name in (
            "NODESCOPE_VERGE_HOME",
            "NODESCOPE_INTERFACE",
            "NODESCOPE_CORE",
            "NODECHECK_HOME",
            "NODECHECK_CORE",
        ):
            os.environ.pop(name, None)

    def test_target_assets_are_disjoint(self):
        digests = set()
        for target in ("linux-amd64", "linux-arm64", "darwin-amd64", "darwin-arm64"):
            for name in registry.names():
                item = registry.artifact(name, target)
                self.assertTrue(item.url.endswith("-" + target))
                self.assertEqual(item.file, name)
                self.assertNotIn(item.sha256, digests)
                digests.add(item.sha256)
        self.assertEqual(len(digests), 28)

    def test_xdg_and_apps(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch("pathlib.Path.home", return_value=Path(tmp)),
        ):
            home = Path(tmp)
            key = unix.IDS[0]
            os.environ["XDG_DATA_HOME"] = str(home / "XDG Data")
            self.assertEqual(linux.discovery()[0][0], home / "XDG Data" / key)
            os.environ["XDG_DATA_HOME"] = "relative"
            self.assertEqual(linux.discovery()[0][0], home / ".local/share" / key)
            self.assertEqual(macos.discovery()[0][0], home / "Library/Application Support" / key)
            self.assertIn(
                home / "Applications/Clash Verge.app/Contents/MacOS", macos.discovery()[1]
            )

    def test_alpha_and_spaces(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "Sample App"
            root.mkdir()
            (root / "clash-verge.yaml").write_text("{}", encoding="utf-8")
            (root / "verge.yaml").write_text("clash_core: verge-mihomo-alpha", encoding="utf-8")
            for name in unix.CORE_NAMES[:2]:
                p = root / name
                p.write_bytes(b"demo")
                p.chmod(0o700)
            with patch.object(
                clash_verge.host, "discovery", return_value=([root], [root], list(unix.CORE_NAMES))
            ):
                folder, core = clash_verge.installation()
            self.assertEqual((folder, core.name), (root.resolve(), "verge-mihomo-alpha"))

    def test_linux_route_metric_and_guard(self):
        table = """Iface Destination Gateway Flags RefCnt Use Metric Mask MTU
utun0 00000000 00000000 0003 0 0 0 00000000 0
eth0 00000000 0101A8C0 0003 0 0 100 00000000 0
eth1 00000000 0101A8C0 0003 0 0 400 00000000 0
bad 00000000 0101A8C0 0201 0 0 20 00000000 0
eth2 00000000 0101A8C0 0003 0 0 1 00000080 0"""
        eligible = {"eth0", "eth1", "bad", "eth2"}
        self.assertEqual(unix.choose_route(linux.proc_routes(table), eligible), "eth0")
        self.assertEqual(unix.choose_route([(10, "eth0"), (10, "eth1")], eligible), "")
        self.assertEqual(unix.choose_route([(10, "utun0")], eligible), "")
        self.assertEqual(
            list(linux.ip_routes("default via 192.0.2.1 dev enp0s1 metric 42")), [(42, "enp0s1")]
        )
        os.environ["NODESCOPE_INTERFACE"] = "eth1"
        self.assertEqual(unix.choose_route([], eligible), "eth1")
        os.environ["NODESCOPE_INTERFACE"] = "missing"
        with self.assertRaises(Problem):
            unix.choose_route([], eligible)

    def test_macos_scoped_routes(self):
        table = """Routing tables
Internet:
Destination Gateway Flags Netif Expire
default link#22 UCS utun3
default 192.0.2.1 UGScIg en0
default 192.0.2.5 UGScg en1
127 localhost UCS lo0"""
        self.assertEqual(unix.choose_route(macos.default_routes(table), {"en0", "en1"}), "en1")
        self.assertEqual(unix.choose_route(macos.default_routes(table), {"en0"}), "en0")
        self.assertEqual(
            list(
                macos.default_routes(
                    "Destination Gateway Flags Refs Use Netif Expire\ndefault 192.0.2.1 UGScg 1 0 en2"
                )
            ),
            [(0, "en2")],
        )

    def test_trace_scoped_to_ingress(self):
        run = Mock(return_value=(0, "demo", ""))
        with patch.object(unix, "executable", side_effect=lambda name: Path(name)):
            unix.trace("tracert", "example.invalid", None, run)
            self.assertEqual(run.call_args.args[0], Path("traceroute"))
            unix.trace("tracert", "2606:4700:4700::1111", None, run)
            self.assertEqual(run.call_args.args[0], Path("traceroute6"))
            unix.trace("pathping", "example.invalid", None, run)
            self.assertEqual(run.call_args.args[0], Path("mtr"))
            for target in ("127.0.0.1", "::1", "10.0.0.2", "-option", "a;echo demo", "::"):
                with self.assertRaises(Problem):
                    unix.trace("tracert", target, None, run)
        with (
            patch.object(unix, "executable", return_value=None),
            self.assertRaisesRegex(Problem, "mtr"),
        ):
            unix.trace("pathping", "example.invalid", None, run)

    @unittest.skipUnless(os.name == "posix", "POSIX process groups")
    def test_child_has_dedicated_session_and_timeout(self):
        stop = threading.Event()
        rc, out, _ = execute(
            Path(sys.executable), ["-c", "import os; print(os.getpid()==os.getpgrp())"], stop, 12
        )
        self.assertEqual((rc, out.strip()), (0, "True"))
        with self.assertRaisesRegex(Problem, "超时"):
            execute(Path(sys.executable), ["-c", "import time;time.sleep(20)"], stop, 0.1)


class WebTests(unittest.TestCase):
    def setUp(self):
        self.ctrl = Mock()
        self.ctrl.refresh.return_value = {"phase": "idle", "rows": []}
        self.ctrl.snapshot.return_value = {"rows": [{"id": 1}], "local": {}}
        self.srv = LocalUI(self.ctrl)
        self.thread = threading.Thread(
            target=self.srv.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True
        )
        self.thread.start()
        self.addCleanup(self.srv.server_close)
        self.addCleanup(self.srv.shutdown)

    def request(self, name, data=None, **headers):
        defaults = {
            "Origin": self.srv.origin,
            "Content-Type": "application/json",
            "X-NodeScope-Token": self.srv.token,
        }
        conn = http.client.HTTPConnection("127.0.0.1", self.srv.server_port, timeout=8)
        try:
            if name == "get":
                conn.request("GET", "/", headers=headers)
            else:
                conn.request(
                    "POST", "/api/" + name, json.dumps(data or []), headers=defaults | headers
                )
            resp = conn.getresponse()
            return resp.status, resp.read()
        finally:
            conn.close()

    def test_bootstrap_does_not_read_profile_or_reveal_token(self):
        code, body = self.request("get")
        self.assertEqual(code, 200)
        self.assertIn(b"connect-src 'self'", body)
        self.assertNotIn(self.srv.token.encode(), body)
        self.ctrl.refresh.assert_not_called()
        self.assertIn("connect-src 'none'", page({"rows": []}, browser=True))
        self.assertEqual(self.request("get", Host="example.invalid")[0], 404)

    def test_api_rejects_cross_origin_and_unspecified_methods(self):
        for headers in [
            {"Host": "example.invalid"},
            {"Origin": "https://example.invalid"},
            {"X-NodeScope-Token": "other"},
            {"Content-Type": "text/plain"},
        ]:
            self.assertEqual(self.request("refresh", **headers)[0], 403)
        self.ctrl.refresh.assert_not_called()
        self.assertEqual(self.request("__dict__")[0], 400)
        self.assertEqual(self.request("export", ["../path"])[0], 400)
        self.assertEqual(self.request("start", ["all"])[0], 400)
        self.assertEqual(self.request("refresh")[0], 200)
        self.assertEqual(json.loads(self.request("export", ["json"])[1])["rows"][0]["id"], 1)
        self.assertEqual(self.request("quit")[0], 200)
        self.assertTrue(self.srv.closing.is_set())
