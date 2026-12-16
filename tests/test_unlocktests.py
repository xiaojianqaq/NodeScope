import json
import threading
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from test_data import EXAMPLE

from nodescope import reporting
from nodescope.components import diagnostics as local_diagnostics
from nodescope.components import unlocktests as ut
from nodescope.core import options as policy
from nodescope.core.models import Problem


class UnlocktestsTests(unittest.TestCase):
    def setUp(self):
        self.stop = threading.Event()
        self.parsed = ut.parse_ut(json.dumps(EXAMPLE), 4)

    def test_official_default(self):
        opts = policy.options({})
        self.assertTrue({"Netflix", "NetflixCDN", "Gemini", "OpenAI"}.issubset(opts["sites"]))
        self.assertEqual(len(opts["sites"]), 41)
        self.assertEqual(opts["families"], [4, 6])
        self.assertEqual(ut.selection(opts, 4), ["-f", "0"])
        self.assertEqual(ut.selection(opts, 6), ["-f", "0"])
        self.assertFalse(opts["modules"])
        self.assertNotIn("ping0", reporting.page().lower())

    def test_selection(self):
        keys = ["Gemini", "OpenAI", "Netflix", "NetflixCDN"]
        opts = policy.options(dict(sites=keys))
        self.assertEqual(ut.selection(opts, 4), ["-test", ",".join(keys)])
        self.assertEqual(
            ut.selection(policy.options(dict(groups=[10, 21])), 4), ["-region", "10,21"]
        )
        self.assertEqual(ut.selection(policy.options(dict(sites=[])), 4), [])
        for invalid in [
            dict(groups=[909]),
            dict(sites=["-test"]),
            dict(families=[]),
            dict(interval=1),
            dict(routes=["route"]),
            dict(modules=["other"]),
            dict(sites=[], echo=False),
        ]:
            with self.assertRaises(Problem):
                policy.options(invalid)

    def test_region_not_inferred(self):
        self.assertEqual(self.parsed[0]["region"], "tw")
        self.assertEqual(self.parsed[1]["region"], "")
        self.assertEqual(self.parsed[2]["kind"], "CDN")
        self.assertEqual(self.parsed[2]["status"], "No")
        self.assertEqual(self.parsed[3]["status"], "Timeout")
        self.assertEqual(len(self.parsed), 4)

    def test_mixed_and_broken(self):
        for data in (
            "{}",
            json.dumps(EXAMPLE),
            "not json",
            json.dumps(dict(EXAMPLE, schema_version="surprise")),
        ):
            with self.assertRaises(Problem):
                ut.parse_ut(data, 6)

    def test_direct_fallback_rejected(self):
        with (
            patch.object(ut, "execute", return_value=(0, json.dumps(EXAMPLE), "")) as run,
            patch.object(ut, "component", return_value="test"),
        ):
            with self.assertRaises(Problem):
                ut.run_ut(
                    policy.options({}),
                    4,
                    SimpleNamespace(url="http://127.0.0.1:1234", hosts=set()),
                    self.stop,
                )
            cmd = run.call_args.args[1]
            self.assertIn("-http-proxy", cmd)
            self.assertIn("-json", cmd)
            self.assertNotIn("-b", cmd)
            self.assertNotIn("-s", cmd)

    def test_retry_only_timeouts(self):
        second = {
            "results": [{"name": "Gemini", "status": "Yes", "region": "us", "ip_version": "ipv4"}]
        }
        with (
            patch.object(
                ut,
                "execute",
                side_effect=[(0, json.dumps(EXAMPLE), ""), (0, json.dumps(second), "")],
            ) as run,
            patch.object(ut, "component", return_value="test"),
        ):
            rows = ut.run_ut(
                policy.options({}),
                4,
                SimpleNamespace(url="http://127.0.0.1:1234", hosts={"example.org"}),
                self.stop,
            )
            self.assertEqual(run.call_args.args[1][:2], ["-test", "Gemini"])
            self.assertEqual(rows[2]["status"], "No")
            self.assertEqual(rows[3]["first_status"], "Timeout")
            self.assertEqual(rows[3]["region"], "us")

    def test_protocol_isolation(self):
        with (
            patch.object(local_diagnostics, "execute", return_value=(0, "raw", "")) as proc,
            patch.object(local_diagnostics, "component", return_value="tool"),
        ):
            self.assertEqual(
                local_diagnostics.diagnostics("securityCheck", [4, 6], self.stop), "raw"
            )
            self.assertEqual(proc.call_args.args[1], ["-c", "both", "-e", "yes", "-l", "zh"])
            self.assertNotIn("UnlockTests", local_diagnostics.MODULES)
            self.assertEqual(
                local_diagnostics.clean("http://foo:secret@127.0.0.1"), "[代理]@127.0.0.1"
            )
