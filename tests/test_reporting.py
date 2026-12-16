import csv
import io
import json
import tempfile
import unittest
from pathlib import Path

from test_data import EXAMPLE, node

from nodescope import reporting
from nodescope.components import unlocktests as ut
from nodescope.core.models import row


class ReportingTests(unittest.TestCase):
    def setUp(self):
        self.parsed = ut.parse_ut(json.dumps(EXAMPLE), 4)
        self.sample = {"ip": "1.1.1.1", "ms": 8, "source": "sample"}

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
        self.assertNotIn("xxxx-credential", data)
        self.assertNotIn("=test </script>", data)
        rows = list(csv.reader(io.StringIO(reporting.report(d, "csv").decode("utf-8-sig"))))
        self.assertEqual(rows[1][1][:2], "'=")
        self.assertEqual(rows[3][11:13], ["", "US"])
        self.assertEqual(rows[2][11:13], ["", ""])
        with tempfile.TemporaryDirectory() as cwd:
            reporting.save_reports(Path(cwd), d)
            self.assertEqual(len(list(Path(cwd).glob("*"))), 4)
