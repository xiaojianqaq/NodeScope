import concurrent.futures as futures
import json
import ssl
import threading
import unittest
from unittest.mock import patch

from test_data import EXAMPLE

from nodescope.components import unlocktests as ut
from nodescope.core import options as policy
from nodescope.network import gateway as proxy
from nodescope.network import probe


class GatewayTests(unittest.TestCase):
    def setUp(self):
        self.stop = threading.Event()
        self.parsed = ut.parse_ut(json.dumps(EXAMPLE), 4)
        self.sample = {"ip": "1.1.1.1", "ms": 8, "source": "sample"}

    def test_address_filter(self):
        for address in [
            "::1",
            "::ffff:8.8.8.8",
            "fe80::1",
            "::",
            "8.8.8.8",
            "ff0e::1",
            "2001:db8::2",
        ]:
            self.assertEqual(proxy.public_ip(address, 6), "")
        self.assertEqual(proxy.public_ip("2606:4700:4700::1111", 6), "2606:4700:4700::1111")
        for address in ["127.0.0.1", "198.18.1.2", "10.0.0.1", "::1", "0.0.0.0", ""]:
            self.assertFalse(proxy.public_ip(address, 4))

    def test_no_v6_no_false_ban(self):
        with (
            patch.object(proxy, "echo", return_value={"ip": ""}),
            patch.object(probe, "run_ut") as run,
        ):
            s = probe.stack_probe("unused", 6, policy.options({}), self.stop)
            self.assertFalse(s["checks"])
            self.assertIn("IPv6", s["error"])
            run.assert_not_called()

    def test_dynamic(self):
        with (
            patch.object(proxy, "echo", side_effect=[self.sample, dict(self.sample, ip="8.8.8.8")]),
            patch.object(probe, "run_ut", return_value=self.parsed),
        ):
            s = probe.stack_probe(
                "http://local:dummy@127.0.0.1:8888", 4, policy.options({}), self.stop
            )
            self.assertEqual(s["binding"], "前后出口不同")
            self.assertEqual(len(s["samples"]), 2)

    def test_trust_cached_and_proxy_pool_private(self):
        with futures.ThreadPoolExecutor(8) as ex:
            ctx = list(ex.map(lambda _: proxy.trusted_context(), range(32)))
        self.assertEqual(len(set(map(id, ctx))), 1)
        self.assertTrue(ctx[0].check_hostname)
        self.assertEqual(ctx[0].verify_mode, ssl.CERT_REQUIRED)
        with (
            proxy.proxy_pool("http://local:foo@127.0.0.1:10001") as a,
            proxy.proxy_pool("http://local:bar@127.0.0.1:10002") as b,
        ):
            self.assertNotEqual(a.proxy_headers, b.proxy_headers)
            self.assertIsNot(a.pools, b.pools)
            self.assertEqual((a.proxy.port, b.proxy.port), (10001, 10002))
        with self.assertRaises(ValueError):
            proxy.proxy_pool("http://example.com:1234")

    def test_echo_fallback_race_and_family(self):
        barrier = threading.Barrier(2)

        def ask(p, url, timeout):
            if "icanhazip" in url:
                return "8.8.8.8"
            barrier.wait(2)
            return "2606:4700:4700::1111" if "ident.me" in url else "::1"

        with patch.object(proxy, "web", side_effect=ask):
            result = proxy.echo("dummy", 6, self.stop)
        self.assertEqual(result["ip"], "2606:4700:4700::1111")
        with patch.object(proxy, "web", return_value="8.8.8.8") as call:
            self.assertEqual(proxy.echo("dummy", 4, self.stop)["ip"], "8.8.8.8")
            call.assert_called_once()
