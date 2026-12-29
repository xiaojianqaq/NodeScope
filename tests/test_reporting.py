import csv
import io
import json
import tempfile
import unittest
from pathlib import Path

from test_data import EXAMPLE, node

from nodescope import __version__, reporting
from nodescope.components import unlocktests as ut
from nodescope.core.models import row


class ReportingTests(unittest.TestCase):
    def setUp(self):
        self.parsed = ut.parse_ut(json.dumps(EXAMPLE), 4)
        self.sample = {"ip": "1.1.1.1", "ms": 8, "source": "sample"}

    def test_first_echo_in_dual_stack_reports(self):
        r = row(node())
        for f, samples, basis in (
            ("4", ["1.1.1.1", "8.8.8.8"], "first"),
            ("6", ["2606:4700:4700::1111"], "single"),
        ):
            r["stacks"][f] = dict(
                samples=samples,
                strict=True,
                security=dict(
                    status="observed",
                    referenceIP=samples[0],
                    basis=basis,
                    fields={"fraud": "5 [1]"},
                    note="demo",
                    report="demo",
                ),
            )
        d = dict(rows=[r], round=1, local={}, when="demo")
        txt = reporting.report(d, "txt").decode("utf-8-sig")
        self.assertIn("v4 1.1.1.1　|　v6 2606:4700:4700::1111", txt)
        self.assertIn("查询 IP　1.1.1.1", txt)
        raw = reporting.report(d, "csv").decode("utf-8-sig")
        v4, v6 = csv.DictReader(io.StringIO(raw))
        self.assertEqual(v4["查询 IP"], "1.1.1.1")
        self.assertIn("8.8.8.8", v4["全部采样"])
        self.assertEqual(v6["查询 IP"], "2606:4700:4700::1111")
        self.assertEqual(v6["回显依据"], "单次回显")
        self.assertEqual(v4["欺诈得分"], v6["欺诈得分"])

    def test_reports(self):
        r = row(node())
        s = {
            "checks": self.parsed,
            "samples": ["1.1.1.1"],
            "before": self.sample,
            "after": self.sample,
            "strict": True,
        }
        r["stacks"] = {"4": s}
        d = dict(rows=[r], round=1, local={"securityCheck": "IPV4 ASN : TEST"}, when="2026-12-14")
        data = reporting.report(d, "html").decode()
        self.assertIn(f'<small id="appVersion">{__version__}</small>', data)
        txt = reporting.report(d, "txt").decode("utf-8-sig")
        self.assertTrue(txt.startswith(f"NodeScope · Region  |  {__version__}"))
        self.assertNotIn("xxxx-credential", data)
        self.assertNotIn("=test </script>", data)
        rows = list(csv.reader(io.StringIO(reporting.report(d, "csv").decode("utf-8-sig"))))
        self.assertEqual(rows[1][1][:2], "'=")
        self.assertEqual(rows[3][11:13], ["", "US"])
        self.assertEqual(rows[2][11:13], ["", ""])
        with tempfile.TemporaryDirectory() as cwd:
            reporting.save_reports(Path(cwd), d)
            self.assertEqual(len(list(Path(cwd).glob("*"))), 4)
