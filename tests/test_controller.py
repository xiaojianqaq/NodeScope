import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from test_data import SYNTHETIC_COUNT, node

from nodescope import __version__
from nodescope import wiring
from nodescope.core.controller import ScanController
from nodescope.core.models import row


def session(folder, preference=None):
    return ScanController(wiring.default_services(), folder, preference)


class ControllerTests(unittest.TestCase):
    def test_all_nodes_offline(self):
        profile = SimpleNamespace(
            nodes=[node(i) for i in range(1, SYNTHETIC_COUNT + 1)], skipped=3, notices=[], tun=False
        )
        with (
            tempfile.TemporaryDirectory() as cwd,
            patch.object(wiring, "load_profile", return_value=profile),
            patch.object(
                wiring, "node_probe", side_effect=lambda p, n, *a: dict(row(n), state="done")
            ),
        ):
            b = session(Path(cwd))
            self.assertFalse(b.start("all", [], {"sites": []}))
            b.wait(5)
            self.assertEqual(b.state()["count"], SYNTHETIC_COUNT)
            self.assertEqual(b.state()["phase"], "done")
            self.assertEqual(b.state()["app_version"], __version__)
            self.assertFalse(b.start("selected", [SYNTHETIC_COUNT], {"sites": []}))
            b.wait(5)
            self.assertEqual(len(b.snapshot()["rows"]), 1)

    def test_local_only(self):
        with (
            tempfile.TemporaryDirectory() as cwd,
            patch.object(wiring, "component", return_value=Path("test")),
            patch.object(wiring, "diagnostics", return_value="raw") as diag,
        ):
            b = session(Path(cwd))
            self.assertFalse(b.start("local", [], {"modules": ["securityCheck"]}))
            b.wait(5)
            diag.assert_called_once()
            self.assertEqual(b.state()["local"]["securityCheck"], "raw")
            self.assertFalse(b.snapshot()["rows"])

    def test_remember_only_worker_count(self):
        p = SimpleNamespace(nodes=[node(1)], skipped=0, notices=[], tun=False)
        with (
            tempfile.TemporaryDirectory() as home,
            patch.object(wiring, "load_profile", return_value=p),
            patch.object(
                wiring, "node_probe", side_effect=lambda p, n, *a: dict(row(n), state="done")
            ),
        ):
            pref = Path(home) / "workers.txt"
            b = session(Path(home), pref)
            self.assertFalse(b.start("all", [], {"sites": [], "workers": 6}))
            b.wait(3)
            self.assertEqual(pref.read_text(), "6")
            self.assertEqual(session(Path(home), pref).state()["suggestedWorkers"], 6)
            pref.write_text("99")
            self.assertEqual(session(Path(home), pref).state()["suggestedWorkers"], 4)
