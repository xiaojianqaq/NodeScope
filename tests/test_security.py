import asyncio
import csv
import io
import json
import struct
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from test_data import node

from nodescope import reporting, wiring
from nodescope.components import security_vm as vm
from nodescope.core.controller import ScanController
from nodescope.core.models import Problem, row
from nodescope.core.options import options
from nodescope.network import gateway, probe, security

TEXT = """项目地址: https://example.org/not-a-real-secret
IPV4 ASN : AS64500 Example
IPV4:
安全得分:
欺诈得分(越低越好): 17 [1]
滥用得分(越低越好): 0 [3]
安全信息:
使用类型: 住宅 [A]
是否代理: 否 [B]
DNS-黑名单: 0
"""
HOSTS = {"api.ip.sb", "api.abuseipdb.com"}
READING = {"ip": "1.1.1.1", "ms": 2, "source": "example"}


class SecurityTests(unittest.TestCase):
    def test_explicit_only_and_scope(self):
        self.assertFalse(options({})["nodeSecurity"])
        self.assertTrue(options(dict(nodeSecurity=True, echo=False))["echo"])
        for value in ("false", "yes", 1, None):
            with self.assertRaises(Problem):
                options(dict(nodeSecurity=value))
        with tempfile.TemporaryDirectory() as d:
            ctrl = ScanController(wiring.default_services(), Path(d))
            self.assertIn("逐节点", ctrl.start("live", [], dict(nodeSecurity=True)))

    def test_isolation_contract(self):
        args = vm.arguments(Path("test"), 4040, "abc", 6)
        self.assertEqual(args[args.index("-nic") + 1], "none")
        self.assertNotIn("-netdev", args)
        self.assertIn("probe.family=6", args[args.index("-append") + 1])
        self.assertEqual(vm.destination(struct.pack("!BH", 2, 443)), b"ipinfo.io:443")
        for pair in [(0, 443), (255, 443), (7, 80), (3, 25), (20, 80)]:
            with self.assertRaises(ValueError):
                vm.destination(struct.pack("!BH", *pair))
        with self.assertRaises(ValueError):
            vm.destination(b"malformed")

    def test_guest_receives_only_the_first_echo(self):
        async def exercise(ip):
            reader = asyncio.StreamReader()
            gate = SimpleNamespace(reference_ip=ip, supplied_ip="", server_address=("127.0.0.1", 1))
            delivered = []

            def feed(kind, channel, data=b""):
                reader.feed_data(vm.FRAME.pack(kind, channel, len(data)) + data)

            def receive(frame):
                kind, channel, _ = vm.FRAME.unpack_from(frame)
                if kind == b"D":
                    delivered.append(frame[vm.FRAME.size :].split(b"\r\n\r\n")[1])
                if (kind, channel) == (b"X", 2):
                    feed(b"R", 0)

            async def drain():
                pass

            writer = SimpleNamespace(write=receive, drain=drain, is_closing=lambda: False)
            # A competing identity lookup must never replace this node's first IP.
            feed(b"O", 1, struct.pack("!BH", 3, 443))
            feed(b"O", 2, struct.pack("!BH", 2, 80))
            feed(b"D", 2, b"GET / HTTP/1.1\r\nHost: ipinfo.")
            feed(b"D", 2, b"io\r\n\r\n")
            await asyncio.wait_for(vm._bridge(reader, writer, gate), timeout=2)
            self.assertEqual(gate.supplied_ip, ip)
            self.assertEqual(len(delivered), 1)
            self.assertEqual(json.loads(delivered[0]), {"ip": ip})

        with patch.object(asyncio, "open_connection", side_effect=AssertionError) as external:
            for ip in ("1.1.1.1", "2606:4700:4700::1111"):
                asyncio.run(exercise(ip))
            external.assert_not_called()

    def test_require_actual_results_and_routed_hosts(self):
        for family, code, body, seen in [
            (4, 0, TEXT, set()),
            (4, 0, TEXT, {"ipinfo.io"}),
            (4, 0, TEXT, {"api.abuseipdb.com"}),
            (6, 0, TEXT, HOSTS),
            (4, 0, TEXT + "\nIPV6:\n", HOSTS),
            (4, 1, TEXT, HOSTS),
            (4, 0, "IPV4:\n安全得分:\n安全信息:\n", HOSTS),
            (4, 0, "没有 IPv4 地址", HOSTS),
            (4, 0, TEXT + "\n127.0.2.5", HOSTS),
        ]:
            result = security.interpret(family, code, body, seen)
            self.assertEqual(result["status"], "unavailable")
            self.assertFalse(result["report"])
        result = security.interpret(4, 0, TEXT, HOSTS)
        self.assertEqual(result["fields"]["fraud"], "17 [1]")
        self.assertEqual(result["fields"]["abuse"], "0 [3]")
        self.assertEqual(result["fields"]["proxy"], "否 [B]")
        self.assertNotIn("DNS-黑名单", result["report"])
        self.assertNotIn("secret", str(result))

    def test_no_route_and_changing_exit(self):
        config = options(dict(sites=[], nodeSecurity=True))
        stop = threading.Event()
        with (
            patch.object(gateway, "echo", return_value={"ip": ""}),
            patch.object(probe, "security_probe") as run,
        ):
            result = probe.stack_probe("unused", 4, config, stop)
            self.assertEqual(result["security"]["status"], "unavailable")
            run.assert_not_called()
        for after, basis in [("8.8.8.8", "first"), ("", "single"), ("1.1.1.1", "consistent")]:
            with (
                patch.object(gateway, "echo", side_effect=[READING, {"ip": after}]),
                patch.object(
                    probe,
                    "security_probe",
                    return_value=security.interpret(4, 0, TEXT, HOSTS, READING["ip"]),
                ) as run,
            ):
                result = probe.stack_probe("unused", 4, config, stop)
                run.assert_called_once_with("unused", 4, stop, None, reference_ip=READING["ip"])
                self.assertEqual(result["security"]["status"], "observed")
                self.assertEqual(result["security"]["basis"], basis)
                self.assertEqual(result["security"]["fields"]["fraud"], "17 [1]")
                self.assertEqual(result["security"]["referenceIP"], READING["ip"])
                self.assertEqual(result["after"]["ip"], after)

    def test_retry_and_late_sample_are_checked_once(self):
        profile = SimpleNamespace()
        selected = node()
        opts = options(dict(sites=[], nodeSecurity=True, families=[4]))
        calls = []

        @contextmanager
        def core(*args):
            calls.append(str(len(calls)))
            yield {selected.id: calls[-1]}

        for count, reads, expected, basis in [
            (1, ["", "1.1.1.1"], "0", "single"),
            (3, ["", "", "1.1.1.1", "8.8.8.8"], "1", "first"),
            (3, ["1.1.1.1", "", "1.1.1.1", "1.1.1.1"], "0", "consistent"),
            (3, ["1.1.1.1", "1.1.1.1", "8.8.8.8", "1.1.1.1"], "0", "first"),
        ]:
            calls.clear()
            with (
                patch.object(probe, "isolated_core", core),
                patch.object(gateway, "echo", side_effect=[{"ip": ip} for ip in reads]),
                patch.object(
                    probe,
                    "security_probe",
                    return_value=security.interpret(4, 0, TEXT, HOSTS, "1.1.1.1"),
                ) as run,
            ):
                out = probe.node_probe(
                    profile, selected, "", dict(opts, samples=count), threading.Event()
                )
                self.assertFalse(out["error"])
                stack = out["stacks"]["4"]
                self.assertEqual(stack["security"]["basis"], basis)
                self.assertEqual(stack["security"]["fields"]["fraud"], "17 [1]")
                self.assertEqual(run.call_count, 1)
                self.assertEqual(run.call_args.args[0], expected)
                self.assertEqual(run.call_args.kwargs["reference_ip"], "1.1.1.1")

    def test_both_families_keep_their_own_first_ip(self):
        config = options(dict(sites=[], nodeSecurity=True))

        def run(proxy, family, stop, limit, *, reference_ip):
            body = TEXT.replace("IPV4", "IPV" + str(family))
            return security.interpret(family, 0, body, HOSTS, reference_ip)

        def echo(proxy, family, stop):
            return {"ip": next(ips[family])}

        ips = {4: iter(["1.1.1.1", "8.8.8.8"]), 6: iter(["2606:4700:4700::1111", ""])}

        @contextmanager
        def core(*args):
            yield {1: "unused"}

        with (
            patch.object(probe, "isolated_core", core),
            patch.object(gateway, "echo", side_effect=echo),
            patch.object(probe, "security_probe", side_effect=run) as calls,
        ):
            stacks = probe.node_probe(None, node(1), "", config, threading.Event())["stacks"]
        self.assertEqual(calls.call_count, 2)
        self.assertEqual(stacks["4"]["security"]["referenceIP"], "1.1.1.1")
        self.assertEqual(stacks["6"]["security"]["referenceIP"], "2606:4700:4700::1111")
        self.assertEqual(stacks["6"]["security"]["basis"], "single")

    def test_missing_or_wrong_input_does_not_produce_a_score(self):
        @contextmanager
        def fake_gateway(*args, **kwargs):
            yield SimpleNamespace(hosts=HOSTS)

        with (
            patch.object(security, "gateway", fake_gateway),
            patch.object(security, "execute_security", return_value=(0, TEXT)) as vm_call,
        ):
            for ip in ("", "::1", "127.0.0.1", "2606:4700:4700::1111"):
                value = security.security_probe("unused", 4, threading.Event(), reference_ip=ip)
                self.assertEqual(value["status"], "unavailable")
            vm_call.assert_not_called()
            result = security.security_probe("unused", 4, threading.Event(), reference_ip="1.1.1.1")
            self.assertEqual(result["status"], "unavailable")
            vm_call.assert_called_once()
        test = {
            "security": security.interpret(4, 0, TEXT, HOSTS, "8.8.8.8"),
            "samples": ["1.1.1.1", "8.8.8.8"],
        }
        security.reconcile(test)
        self.assertEqual(test["security"]["status"], "unavailable")

    def test_concurrent_nodes_use_independent_endpoints(self):
        profile = SimpleNamespace(
            nodes=[node(i) for i in range(1, 62)], notices=[], tun=False, skipped=0
        )
        lock = threading.Lock()
        active = set()
        peak = 0
        barrier = threading.Barrier(4)

        @contextmanager
        def fake_core(p, selected, iface, stop):
            n = selected[0]
            yield {n.id: str(n.id)}

        @contextmanager
        def fake_gateway(proxy, family, stop, strict, bind6):
            self.assertTrue(strict)
            self.assertFalse(bind6)
            yield SimpleNamespace(idx=int(proxy), hosts=HOSTS)

        def fake_vm(gate, family, stop):
            nonlocal peak
            self.assertEqual(gate.reference_ip, READING["ip"])
            gate.supplied_ip = gate.reference_ip
            with lock:
                active.add(gate.idx)
                peak = max(peak, len(active))
            try:
                if gate.idx <= 4:
                    barrier.wait(4)
                if gate.idx == 7:
                    raise Problem("模拟超时")
                return 0, TEXT.replace("17 [1]", f"{gate.idx} [1]")
            finally:
                with lock:
                    active.remove(gate.idx)

        with (
            tempfile.TemporaryDirectory() as home,
            patch.object(probe, "isolated_core", fake_core),
            patch.object(security, "gateway", fake_gateway),
            patch.object(security, "execute_security", fake_vm),
            patch.object(gateway, "echo", return_value=READING),
        ):
            services = replace(
                wiring.default_services(),
                load_profile=lambda: profile,
                ensure_security=lambda: Path(home),
                ensure_component=lambda _: self.fail("unexpected component"),
                diagnose=lambda *a: self.fail("local fallback"),
            )
            ctrl = ScanController(services, Path(home))
            self.assertFalse(
                ctrl.start("all", [], dict(sites=[], workers=8, families=[4], nodeSecurity=True))
            )
            self.assertEqual(ctrl.wait(9)["phase"], "done")
            rows = ctrl.snapshot()["rows"]
            self.assertEqual(len(rows), 61)
            self.assertEqual(peak, 4)
            for item in rows:
                result = item["stacks"]["4"]["security"]
                if item["id"] == 7:
                    self.assertEqual(result["status"], "unavailable")
                else:
                    self.assertEqual(result["fields"]["fraud"], str(item["id"]) + " [1]")

    def test_cancellation_waiting_for_vm(self):
        stop = threading.Event()
        sem = threading.BoundedSemaphore(1)
        sem.acquire()
        with ThreadPoolExecutor(1) as pool, patch.object(security, "execute_security") as runner:
            job = pool.submit(
                security.security_probe, "unused", 6, stop, sem, reference_ip="2606:4700:4700::1111"
            )
            stop.set()
            self.assertEqual(job.result(2)["status"], "unavailable")
            runner.assert_not_called()
        sem.release()

    def test_report_formats(self):
        sec = security.interpret(4, 0, TEXT, HOSTS)
        r = dict(row(node()), state="done", stacks={"4": {"security": sec, "checks": []}})
        d = dict(rows=[r], round=1, local={}, when="demo", options={"nodeSecurity": True})
        for fmt in ("json", "txt", "csv", "html"):
            raw = reporting.report(d, fmt).decode("utf-8-sig")
            self.assertIn("17 [1]", raw)
            self.assertNotIn("not-a-real-secret", raw)
        cols, values = list(csv.reader(io.StringIO(reporting.report(d, "csv").decode("utf-8-sig"))))
        self.assertEqual(len(cols), len(values))
        self.assertIn("是否代理", values[cols.index("原版风控报告")])
