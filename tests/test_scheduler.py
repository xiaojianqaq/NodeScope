import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from test_data import SYNTHETIC_COUNT, node

from nodescope import wiring
from nodescope.core import options as policy
from nodescope.core import scheduler
from nodescope.core.controller import ScanController
from nodescope.core.models import Problem, row


def session(folder, preference=None):
    return ScanController(wiring.default_services(), folder, preference)


class SchedulerTests(unittest.TestCase):
    def setUp(self):
        self.stop = threading.Event()

    def test_worker_bounds_and_budget(self):
        self.assertEqual(policy.options({})["workers"], 4)
        for w in [0, 9, True, "4", 2.5]:
            with self.assertRaises(Problem):
                policy.options({"workers": w})
        for w in range(1, 9):
            for families in [[4], [6], [4, 6]]:
                opts = policy.options({"workers": w, "families": families})
                n, platforms = policy.network_budget(opts, SYNTHETIC_COUNT)
                self.assertEqual(n, w)
                self.assertLessEqual(n * platforms * len(families), 48)
                self.assertEqual(policy.network_budget(opts, 1), (1, 6))

    def test_concurrent_nodes_unique_and_in_order(self):
        ids = list(range(1, SYNTHETIC_COUNT + 1))
        p = SimpleNamespace(nodes=[node(i) for i in ids], skipped=0, notices=[], tun=False)
        lock = threading.Lock()
        active = set()
        seen = []
        peak = 0
        barrier = threading.Barrier(4)
        fifth = threading.Event()

        def slow(profile, n, iface, opts, stop):
            nonlocal peak
            with lock:
                active.add(n.id)
                peak = max(peak, len(active))
                seen.append(n.id)
            if n.id <= 4:
                barrier.wait(3)
            if n.id == 1:
                if not fifth.wait(2):
                    raise RuntimeError("Queue did not refill")
            if n.id == 5:
                fifth.set()
            time.sleep(0.004)
            with lock:
                active.remove(n.id)
            return dict(row(n), state="done", time=str(n.id))

        with (
            tempfile.TemporaryDirectory() as home,
            patch.object(wiring, "load_profile", return_value=p),
            patch.object(wiring, "node_probe", side_effect=slow),
        ):
            b = session(Path(home))
            self.assertEqual(b.start("all", [], {"sites": [], "workers": 4}), "")
            b.wait(6)
            d = b.snapshot()
            self.assertEqual((d["phase"], d["count"], peak), ("done", SYNTHETIC_COUNT, 4))
            self.assertEqual(sorted(seen), ids)
            self.assertEqual([n["time"] for n in d["rows"]], list(map(str, ids)))
            self.assertTrue(all(r["seconds"] >= 0 and r["started"] for r in d["rows"]))
            self.assertGreater(d["elapsed"], 0)

    def test_stop_does_not_start_queued_work(self):
        p = SimpleNamespace(tun=False)
        seen = []
        barrier = threading.Barrier(3, action=self.stop.set)

        def trip(profile, n, iface, opts, stop):
            seen.append(n.id)
            barrier.wait(3)
            return dict(row(n), state="stopped")

        with patch.object(wiring, "node_probe", side_effect=trip):
            scheduler.scan(
                wiring.default_services(),
                p,
                [node(i) for i in range(1, SYNTHETIC_COUNT + 1)],
                policy.options({"workers": 3}),
                self.stop,
                lambda _: None,
                lambda *_: None,
            )
        self.assertEqual(sorted(seen), [1, 2, 3])

    def test_bad_node_isolation(self):
        seen = {}

        def work(profile, n, *a):
            if n.id == 3:
                raise RuntimeError("private configuration")
            return dict(row(n), state="done")

        with patch.object(wiring, "node_probe", side_effect=work):
            scheduler.scan(
                wiring.default_services(),
                SimpleNamespace(tun=False),
                [node(i) for i in range(1, 8)],
                policy.options({}),
                self.stop,
                lambda r: seen.update({r["id"]: r}),
                lambda *_: None,
            )
        self.assertEqual(len(seen), 7)
        self.assertEqual([k for k, r in seen.items() if r["error"]], [3])
        self.assertNotIn("private configuration", str(seen))

    def test_recovery_is_single_slot_and_does_not_repeat_valid_nodes(self):
        p = SimpleNamespace(tun=False)
        counts = []
        finished = []
        recovering = []
        lock = threading.Lock()

        def attempt(profile, n, iface, opts, stop):
            retry = bool(opts.get("_recovery"))
            ok = n.id == 1 or (retry and n.id != 4)
            with lock:
                counts.append((n.id, retry))
                if retry:
                    recovering.append(n.id)
                    if len(recovering) > 1:
                        raise AssertionError("two retries")
            if retry:
                time.sleep(0.03)
                with lock:
                    recovering.remove(n.id)
            stacks = {
                v: {"samples": ["1.1.1.1"] if ok and v == "4" else [], "checks": []}
                for v in ["4", "6"]
            }
            return dict(row(n), state="done", stacks=stacks)

        with patch.object(wiring, "node_probe", side_effect=attempt):
            scheduler.scan(
                wiring.default_services(),
                p,
                [node(i) for i in range(1, 7)],
                policy.options({"workers": 3}),
                self.stop,
                lambda r: finished.append(r) if r["state"] == "done" else None,
                lambda *_: None,
            )
        self.assertEqual(
            sorted(counts),
            sorted([(i, False) for i in range(1, 7)] + [(i, True) for i in range(2, 7)]),
        )
        self.assertEqual(len(finished), 6)
        self.assertFalse(any(r["error"] for r in finished))
        self.assertEqual(sum(r["rechecked"] for r in finished), 5)
        self.assertEqual(sum(not r["stacks"]["4"]["samples"] for r in finished), 1)

    def test_can_disable_recovery(self):
        result = dict(row(node()), state="done", stacks={"4": {"samples": [], "checks": []}})
        self.assertTrue(scheduler.needs_recovery(node(), result, policy.options({"families": [4]})))
        for change in (
            {"recover": False},
            {"samples": 3},
            {"echo": False},
            {"routes": ["tracert"]},
        ):
            self.assertFalse(
                scheduler.needs_recovery(
                    node(), result, policy.options({"families": [4], **change})
                )
            )
        self.assertFalse(scheduler.needs_recovery(None, result, policy.options({"families": [4]})))
        result["stacks"]["4"]["checks"] = [{"status": "No"}]
        self.assertFalse(
            scheduler.needs_recovery(node(), result, policy.options({"families": [4]}))
        )
