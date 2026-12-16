"""All profiles are short, artificial and created in a temporary directory."""

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from nodescope.core.models import Problem, row
from nodescope.network.mihomo import CoreError, core_config
from nodescope.providers import clash_verge as verge


class ProfileTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.core = Path(sys.executable)
        self.primary = {
            "name": "alpha",
            "type": "ss",
            "server": "a.example.invalid",
            "port": 443,
            "password": "fixture-only",
        }
        self.other = dict(self.primary, name="beta", server="b.example.invalid")
        self.write(
            "clash-verge.yaml",
            {"proxies": [dict(self.primary, udp=True), self.other], "mixed-port": 7890},
        )

    def write(self, name, data):
        file = self.root / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(json.dumps(data), encoding="utf8")

    def test_active_subscription_only_and_secret_free_rows(self):
        self.write(
            "profiles.yaml",
            {
                "current": "current",
                "items": [
                    {"uid": "other", "file": "other.yaml"},
                    {"uid": "current", "file": "current.yaml"},
                ],
            },
        )
        self.write(
            "profiles/current.yaml",
            {
                "proxies": [
                    self.primary,
                    dict(self.other, name="剩余流量 5 GB"),
                    {"name": "rule", "type": "select"},
                ]
            },
        )
        self.write("profiles/other.yaml", {"proxies": [self.other]})
        profile = verge.parse_profile(self.root, self.core)
        self.assertEqual([n.name for n in profile.nodes], ["alpha"])
        self.assertTrue(profile.nodes[0].config["udp"])
        self.assertEqual(profile.skipped, 1)
        self.assertNotIn("fixture-only", repr(profile))
        self.assertNotIn("fixture-only", json.dumps(row(profile.nodes[0])))
        self.assertNotIn("fixture-only", verge.safe_name("alpha token=fixture-only"))

    def test_cached_provider_and_override(self):
        self.write(
            "clash-verge.yaml",
            {
                "proxy-providers": {
                    "collection": {
                        "path": "providers/cache.yaml",
                        "override": {"additional-prefix": "Demo "},
                    }
                }
            },
        )
        self.write("providers/cache.yaml", {"proxies": [self.other]})
        profile = verge.parse_profile(self.root, self.core)
        self.assertEqual(profile.nodes[0].name, "Demo beta")
        self.assertEqual(profile.nodes[0].source, "代理集 1")

    def test_confined_profile_path_and_invalid_yaml_errors(self):
        inner = self.root / "profiles"
        inner.mkdir()
        self.assertIsNone(verge.inside(inner, "../clash-verge.yaml"))
        self.assertIsNone(verge.inside(inner, "//hostname/file"))
        (self.root / "clash-verge.yaml").write_text("broken: [fixture-only", encoding="utf8")
        with self.assertRaises(Problem) as err:
            verge.parse_profile(self.root, self.core)
        self.assertNotIn("fixture-only", str(err.exception))

    def test_explicit_paths_do_not_require_windows_discovery(self):
        with (
            patch.object(verge.host, "discovery", return_value=([], [], [])),
            patch.dict(
                os.environ,
                {"NODESCOPE_VERGE_HOME": str(self.root), "NODESCOPE_CORE": str(self.core)},
            ),
        ):
            profile = verge.load_profile()
        self.assertEqual(profile.folder, self.root.resolve())
        self.assertEqual(verge.live_proxy(profile), "http://127.0.0.1:7890")

    def test_sessions_reject_other_traffic_and_never_write_credentials(self):
        profile = verge.parse_profile(self.root, self.core)
        before = {p: p.read_bytes() for p in self.root.iterdir() if p.is_file()}
        first, proxies, _ = core_config(profile, [profile.nodes[0]], "")
        second, _, _ = core_config(profile, [profile.nodes[0]], "")
        self.assertEqual(first["rules"], ["MATCH,REJECT"])
        self.assertFalse(first["allow-lan"])
        self.assertFalse(first["tun"]["enable"])
        self.assertEqual(first["listeners"][0]["listen"], "127.0.0.1")
        self.assertNotEqual(first["listeners"][0]["users"], second["listeners"][0]["users"])
        self.assertEqual(list(proxies), [1])
        self.assertEqual(before, {p: p.read_bytes() for p in self.root.iterdir() if p.is_file()})

    def test_dialer_chain_and_loop(self):
        profile = verge.parse_profile(self.root, self.core)
        first, second = profile.nodes
        second.config["dialer-proxy"] = first.name
        cfg, _, _ = core_config(profile, [second], "")
        self.assertEqual(cfg["proxies"][1]["dialer-proxy"], "node1")
        first.config["dialer-proxy"] = second.name
        with self.assertRaises(CoreError):
            core_config(profile, [second], "")
