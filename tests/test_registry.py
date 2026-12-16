"""Use short inert data instead of running, downloading or redistributing tools."""

import hashlib
import io
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from nodescope.components import registry
from nodescope.core.models import Problem
from nodescope.platforms import platform_key


class ManifestTests(unittest.TestCase):
    def test_every_windows_component_has_a_distinct_pin(self):
        target = platform_key("win32", "AMD64")
        records = [registry.artifact(name, target) for name in registry.names()]
        self.assertEqual(len(set(r.sha256 for r in records)), 7)
        self.assertEqual(len(set(r.file for r in records)), 7)
        self.assertTrue(all(r.file.endswith(".exe") for r in records))

    def test_no_windows_fallback_for_another_target(self):
        self.assertEqual(platform_key("darwin", "arm64"), "darwin-arm64")
        self.assertEqual(platform_key("linux", "x86_64"), "linux-amd64")
        self.assertEqual(platform_key("linux", "aarch64"), "linux-arm64")
        with self.assertRaises(Problem):
            registry.artifact("UnlockTests", "unsupported-arch")
        with self.assertRaises(Problem):
            registry.artifact("../other", "windows-amd64")


class RegistryTests(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.source = self.home / "offline"
        self.source.mkdir()
        self.dest = self.home / "installed"
        self.content = b"test fixture, never executed"
        self.spec = registry.Artifact(
            "UnlockTests.exe",
            hashlib.sha256(self.content).hexdigest(),
            "https://example.invalid/tool",
        )
        self.original = self.source / self.spec.file
        self.original.write_bytes(self.content)
        self.enterContext(patch.object(registry, "artifact", return_value=self.spec))
        self.enterContext(patch.dict(os.environ, {"NODESCOPE_COMPONENT_DIR": str(self.dest)}))
        self.download = self.enterContext(
            patch.object(registry, "urlopen", side_effect=AssertionError("no network"))
        )

    def test_lookup_does_not_create_directory_or_download(self):
        with self.assertRaises(Problem):
            registry.component("UnlockTests")
        self.assertFalse(self.dest.exists())
        self.download.assert_not_called()

    def test_explicit_local_import_is_idempotent(self):
        path = registry.install("UnlockTests", self.source)
        # A temporary directory may use a Windows short name or a macOS /var alias.
        self.assertTrue(path.samefile(self.dest / self.spec.file))
        self.assertEqual(path.read_bytes(), self.content)
        self.assertEqual(path, registry.install("UnlockTests"))
        self.download.assert_not_called()

    def test_wrong_digest_never_activated(self):
        self.original.write_bytes(b"changed upstream")
        with self.assertRaises(Problem):
            registry.install("UnlockTests", self.source)
        self.assertFalse((self.dest / self.spec.file).exists())

    def test_same_mtime_tamper_detected_and_not_replaced(self):
        path = registry.install("UnlockTests", self.source)
        old = path.stat()
        path.write_bytes(b"x" * old.st_size)
        os.utime(path, ns=(old.st_atime_ns, old.st_mtime_ns))
        with self.assertRaises(Problem):
            registry.component("UnlockTests")
        with self.assertRaises(Problem):
            registry.install("UnlockTests", self.source)
        self.assertEqual(path.read_bytes(), b"x" * old.st_size)

    def test_explicit_download_verified_before_activation(self):
        response = io.BytesIO(self.content)
        response.geturl = lambda: "https://example.invalid/download"
        self.download.side_effect = None
        self.download.return_value = response
        self.assertEqual(registry.install("UnlockTests").read_bytes(), self.content)
        self.download.assert_called_once()
        self.assertEqual(self.download.call_args.args[0], self.spec.url)
        self.assertTrue(self.download.call_args.kwargs["context"].check_hostname)

    def test_redirect_to_http_refused(self):
        response = io.BytesIO(self.content)
        response.geturl = lambda: "http://example.invalid/download"
        self.download.side_effect = None
        self.download.return_value = response
        with self.assertRaises(Problem):
            registry.install("UnlockTests")
        self.assertFalse(self.dest.exists())
