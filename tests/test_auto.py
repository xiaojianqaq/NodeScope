"""Exercise first-run preparation with inert local files and no real subscription."""

import hashlib
import io
import json
import os
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock, patch
from zipfile import ZipFile

from test_data import node

from nodescope import reporting, wiring
from nodescope.components import bundle, registry, security_vm
from nodescope.core.controller import ScanController
from nodescope.core.models import Problem, Profile, row


def packed(items):
    buf = io.BytesIO()
    with ZipFile(buf, "w") as z:
        for name, data in items.items():
            z.writestr(name, data)
    return buf.getvalue()


def sha(value):
    return hashlib.sha256(value).hexdigest()


class AutomaticTests(unittest.TestCase):
    def setUp(self):
        self.temp = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.enterContext(
            patch.dict(
                os.environ,
                {
                    "NODESCOPE_DATA_DIR": str(self.temp),
                    "NODESCOPE_COMPONENT_DIR": "",
                    "NODESCOPE_SECURITY_VM": "",
                },
            )
        )
        self.files = {
            "runner.cpio.gz": b"guest",
            "vmlinuz-x86_64": b"kernel",
            "emulator/qemu-system-x86_64.exe": b"fixture",
            "emulator/lib.dll": b"library",
            "emulator/share/bios.bin": b"firmware",
        }
        index = json.dumps({k: sha(v) for k, v in self.files.items()}).encode()
        self.spec = registry.Artifact(
            "securityCheck.exe", sha(b"native"), "https://example.invalid/"
        )
        self.resources = {
            bundle.INDEX_ID: index,
            bundle.RUNTIME_ID: packed(self.files),
            bundle.NATIVE["securityCheck"]: packed({self.spec.file: b"native"}),
        }
        self.enterContext(patch.object(bundle, "INDEX_SHA256", sha(index)))
        self.resource = self.enterContext(
            patch.object(bundle, "_resource", side_effect=lambda n, size: self.resources.get(n))
        )
        self.enterContext(patch.object(registry, "artifact", return_value=self.spec))
        self.download = self.enterContext(
            patch.object(registry, "urlopen", side_effect=AssertionError("network"))
        )
        bundle._index.cache_clear()
        self.addCleanup(bundle._index.cache_clear)
        self.addCleanup(bundle._digest.cache_clear)

    def test_lookup_is_inert_concurrent_install_is_once(self):
        self.assertTrue(bundle.included())
        self.assertIn('"offlineTools":true', reporting.page())
        self.assertFalse(bundle.runtime_dir().exists())
        with ThreadPoolExecutor(max_workers=6) as pool:
            paths = list(pool.map(lambda _: security_vm.runtime(), range(8)))
        self.assertEqual(set(paths), {bundle.runtime_dir()})
        loads = [c for c in self.resource.call_args_list if c.args[0] == bundle.RUNTIME_ID]
        self.assertEqual(len(loads), 1)
        for key, value in self.files.items():
            self.assertEqual((paths[0] / key).read_bytes(), value)
        self.assertFalse(registry.component_home().exists())
        self.download.assert_not_called()

    def test_unexpected_zip_member_or_digest_never_published(self):
        for values in (
            dict(self.files, **{"../outside": b"unsafe"}),
            dict(self.files, **{"emulator/lib.dll": b"changed"}),
        ):
            self.resources[bundle.RUNTIME_ID] = packed(values)
            with self.assertRaises(Problem):
                bundle.ensure_runtime()
            self.assertFalse(bundle.runtime_dir().exists())
            self.assertEqual(list(bundle.runtime_dir().parent.iterdir()), [])

    def test_invalid_index_and_cached_dll_fail_closed(self):
        root = bundle.ensure_runtime()
        dll = root / "emulator/lib.dll"
        dll.write_bytes(b"tampered")
        with self.assertRaises(Problem):
            bundle.ensure_runtime()
        self.assertEqual(dll.read_bytes(), b"tampered")
        bundle._index.cache_clear()
        self.resources[bundle.INDEX_ID] = b"{}"
        with self.assertRaises(Problem):
            bundle.ensure_runtime()

    def test_native_is_prepared_only_on_selection_and_reused(self):
        with self.assertRaises(Problem):
            registry.component("securityCheck")
        with self.assertRaises(Problem):
            registry.prepare_for_scan("speedtest")
        self.assertFalse(registry.component_home().exists())
        services = replace(wiring.default_services(), diagnose=Mock(return_value="demo"))
        ctrl = ScanController(services, self.temp / "reports")
        self.assertFalse(ctrl.start("local", [], {"modules": ["securityCheck"]}))
        self.assertEqual(ctrl.wait(4)["phase"], "done")
        self.assertEqual(registry.component("securityCheck").read_bytes(), b"native")
        services.diagnose.assert_called_once()
        self.assertFalse(bundle.runtime_dir().exists())
        self.resources.pop(bundle.NATIVE["securityCheck"])
        self.assertEqual(registry.prepare_for_scan("securityCheck").read_bytes(), b"native")
        self.download.assert_not_called()

    def test_no_fallback_or_execution_on_bad_bundle(self):
        self.resources[bundle.NATIVE["securityCheck"]] = packed({self.spec.file: b"changed"})
        services = replace(wiring.default_services(), diagnose=Mock())
        ctrl = ScanController(services, self.temp / "reports")
        self.assertFalse(ctrl.start("local", [], {"modules": ["securityCheck"]}))
        state = ctrl.wait(4)
        self.assertEqual(state["phase"], "error")
        self.assertIn("摘要", state["error"])
        self.assertFalse(registry.component_home().exists())
        services.diagnose.assert_not_called()
        self.download.assert_not_called()

    def test_full_bundle_prepares_every_tool_without_downloading(self):
        names = registry.names()
        self.assertEqual(set(names), set(bundle.NATIVE))
        self.assertEqual(len(set(bundle.NATIVE.values())), len(names))
        specs = {}
        for name in names:
            content = ("fixture-" + name).encode()
            filename = name + ".exe"
            specs[name] = registry.Artifact(filename, sha(content), "https://example.invalid/")
            self.resources[bundle.NATIVE[name]] = packed({filename: content})
        profile = Profile(self.temp, self.temp / "unused", [node(1)], 0, [], False, {})
        checks = Mock(return_value="done")
        services = replace(
            wiring.default_services(),
            load_profile=lambda: profile,
            probe_node=Mock(return_value=dict(row(node(1)), state="done")),
            diagnose=checks,
        )
        ctrl = ScanController(services, self.temp / "reports")
        with patch.object(registry, "artifact", side_effect=specs.__getitem__):
            self.assertFalse(ctrl.start("local", [], {"modules": ["speedtest"]}))
            self.assertEqual(ctrl.wait(4)["phase"], "done")
            self.assertEqual(
                [p.name for p in registry.component_home().iterdir()], ["speedtest.exe"]
            )
            checks.reset_mock()
            self.assertFalse(
                ctrl.start(
                    "all",
                    [],
                    {"sites": ["OpenAI"], "modules": list(names[1:]), "nodeSecurity": True},
                )
            )
            result = ctrl.wait(4)
            self.assertEqual(result["phase"], "done", result.get("error"))
            self.assertEqual(set(result["local"]), set(names[1:]))
            self.assertEqual(checks.call_count, len(names) - 1)
            for name in names:
                self.assertEqual(
                    registry.component(name).read_bytes(), ("fixture-" + name).encode()
                )
            self.assertTrue(bundle.runtime_dir().is_dir())
        self.download.assert_not_called()

    def test_missing_speedtest_stops_before_running(self):
        services = replace(wiring.default_services(), diagnose=Mock())
        ctrl = ScanController(services, self.temp / "reports")
        self.assertFalse(ctrl.start("local", [], {"modules": ["speedtest"]}))
        state = ctrl.wait(4)
        self.assertEqual(state["phase"], "error")
        self.assertIn("内置组件", state["error"])
        services.diagnose.assert_not_called()
        self.download.assert_not_called()

    def test_normal_local_check_uses_pinned_source_only_if_requested(self):
        self.resources.clear()
        with patch.object(registry, "_read_source", return_value=b"native") as read:
            with self.assertRaises(Problem):
                registry.prepare_for_scan("UnlockTests")
            read.assert_not_called()
            registry.prepare_for_scan("securityCheck")
            registry.prepare_for_scan("securityCheck")
            read.assert_called_once_with(self.spec, None)

    def test_preparation_stops_before_dispatch(self):
        entered, release = threading.Event(), threading.Event()

        def prepare():
            entered.set()
            release.wait(3)
            return self.temp

        p = Profile(self.temp, self.temp / "unused", [node(1)], 0, [], False, {})
        services = replace(
            wiring.default_services(),
            load_profile=lambda: p,
            ensure_security=prepare,
            diagnose=Mock(),
            probe_node=Mock(return_value=row(node(1))),
        )
        ctrl = ScanController(services, self.temp / "reports")
        opts = {"sites": [], "nodeSecurity": True}
        self.assertTrue(ctrl.start("selected", [], opts))
        self.assertFalse(entered.is_set())
        self.assertFalse(ctrl.start("all", [], opts))
        try:
            self.assertTrue(entered.wait(2))
            self.assertEqual(ctrl.state()["phase"], "preparing")
            self.assertIn("节点 IP 纯净度", ctrl.state()["message"])
            self.assertTrue(ctrl.start("all", [], opts))
            ctrl.stop()
        finally:
            release.set()
        self.assertEqual(ctrl.wait(3)["phase"], "stopped")
        services.probe_node.assert_not_called()
        services.diagnose.assert_not_called()
