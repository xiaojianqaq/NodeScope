"""Read a finished bundle, check its files and compare the application to the source tree."""

import argparse
import json
import plistlib
import tarfile
from pathlib import Path
from zipfile import ZipFile

from build_posix import LABELS, LOCK, SITE, check_path, native
from source_archive import ROOT, audited


def read_bundle(path, mac):
    if mac:
        with ZipFile(path) as z:
            for entry in z.infolist():
                yield entry.filename, entry.external_attr >> 16, z.read(entry)
    else:
        with tarfile.open(path, "r|gz") as t:
            for entry in t:
                if not entry.isfile():
                    raise ValueError("Unexpected archive entry")
                yield entry.name, entry.mode, t.extractfile(entry).read()


def verify(target, directory, sources):
    mac = target.startswith("darwin")
    name = "NodeScope-" + LABELS[target] + (".zip" if mac else ".tar.gz")
    prefix = "NodeScope/" + ("NodeScope.app/Contents/Resources/" if mac else "")
    main = "NodeScope/" + ("NodeScope.app/Contents/MacOS/NodeScope" if mac else "NodeScope")
    expected = {
        prefix + SITE + p.removeprefix("src/"): data
        for p, data in sources.items()
        if p.startswith("src/")
    }
    expected["NodeScope/LICENSE"] = sources["LICENSE"]
    expected["NodeScope/THIRD_PARTY.md"] = sources["THIRD_PARTY.md"]
    seen = set()
    folded = set()
    count = 0
    for key, mode, data in read_bundle(directory / name, mac):
        check_path(key)
        if (
            not key.startswith("NodeScope/")
            or key.casefold() in folded
            or key.endswith((".exe", ".dll", ".pyc", ".yaml"))
        ):
            raise ValueError("Unexpected or duplicate file " + key)
        seen.add(key)
        folded.add(key.casefold())
        if key in expected and data != expected[key]:
            raise ValueError("Project source mismatch " + key)
        if key.startswith(prefix + SITE + "nodescope/") and key not in expected:
            raise ValueError("Unlisted application file " + key)
        if key in (main, prefix + "python/bin/python3.12") and mode & 0o111 != 0o111:
            raise ValueError("Not executable " + key)
        if key == main:
            if (
                not data.startswith(b"#!/bin/sh\n")
                or b"\r" in data
                or b'-m nodescope "$@"' not in data
            ):
                raise ValueError("Damaged launcher")
        if key == prefix + "RUNTIME.json":
            spec = json.loads(data)
            if spec["target"] != target or spec["files"] != {
                k: LOCK["files"][k] for k in LOCK["targets"][target]
            }:
                raise ValueError("Unexpected runtime dependencies")
        if key.endswith("/Info.plist") and key == "NodeScope/NodeScope.app/Contents/Info.plist":
            info = plistlib.loads(data)
            if info["CFBundleExecutable"] != "NodeScope" or info["CFBundlePackageType"] != "APPL":
                raise ValueError("Invalid app bundle metadata")
        if key.endswith((".so", ".dylib", ".so.1.0", "bin/python3.12", ".so.6")):
            if not native(data, target):
                raise ValueError("Bad binary architecture " + key)
            count += 1
    required = {
        main,
        prefix + "python/bin/python3.12",
        prefix + "RUNTIME.json",
        prefix + SITE + "certifi/cacert.pem",
        prefix + "python/lib/python3.12/LICENSE.txt",
        "NodeScope/START.md",
    }
    if mac:
        required.update(
            {
                "NodeScope/NodeScope.app/Contents/Info.plist",
                prefix + "python/lib/libpython3.12.dylib",
                prefix + "licenses/LICENSE-proxy-tools.txt",
                prefix + SITE + "webview/platforms/cocoa.py",
                prefix + SITE + "AppKit/__init__.py",
                prefix + SITE + "WebKit/__init__.py",
            }
        )
    missing = (required | set(expected)) - seen
    if missing:
        raise ValueError(f"Missing resources {sorted(missing)}")
    print(
        f"{target} OK · {len(seen)} files · {count} native binaries · {len(expected)} source/asset matches"
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target", choices=sorted(LABELS), action="append")
    parser.add_argument("--dir", type=Path, default=ROOT / "dist")
    args = parser.parse_args()
    sources = audited(ROOT)
    for key in args.target or LABELS:
        verify(key, args.dir, sources)


if __name__ == "__main__":
    main()
