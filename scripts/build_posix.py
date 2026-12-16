"""Cross-package portable Linux and macOS builds from audited sources and pinned inputs."""

from __future__ import annotations

import argparse
import gzip
import hashlib
import io
import json
import plistlib
import re
import tarfile
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.request import urlopen
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from source_archive import ROOT, audited

LOCK = json.loads((ROOT / "scripts/runtime-lock.json").read_text("utf8"))
SITE = "python/lib/python3.12/site-packages/"
LABELS = {
    "darwin-amd64": "macOS-Intel",
    "darwin-arm64": "macOS-AppleSilicon",
    "linux-amd64": "Linux-x86_64",
    "linux-arm64": "Linux-ARM64",
}
LAUNCH = """#!/bin/sh
set -eu
umask 077
here=$(CDPATH= cd -P "$(dirname "$0")@RES@" && pwd)
exec "$here/python/bin/python3.12" -I -B -m nodescope "$@"
"""


def fetch(name, cache, offline):
    spec = LOCK["files"][name]
    if Path(name).name != name or not spec["url"].startswith(
        (
            "https://files.pythonhosted.org/",
            "https://github.com/astral-sh/python-build-standalone/releases/download/",
            "https://raw.githubusercontent.com/",
        )
    ):
        raise ValueError("Unexpected dependency source")
    p = cache / name
    if not p.is_file():
        if offline:
            raise FileNotFoundError(p)
        with urlopen(spec["url"], timeout=150) as r:
            data = r.read(96 * 1024 * 1024)
        if hashlib.sha256(data).hexdigest() != spec["sha256"]:
            raise ValueError("Unexpected download hash " + name)
        cache.mkdir(exist_ok=True, parents=True)
        with TemporaryDirectory(dir=cache) as tmp:
            temp = Path(tmp) / name
            temp.write_bytes(data)
            temp.replace(p)
    with p.open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != spec["sha256"]:
            raise ValueError("Invalid cache hash " + name)
    return p


def check_path(name):
    if (
        not name
        or "\\" in name
        or ":" in name
        or any(p in ("", ".", "..") for p in name.split("/"))
    ):
        raise ValueError("Unexpected path " + name)


def contents(path):
    if path.name.startswith("cpython-"):
        with tarfile.open(path, "r:gz") as tf:
            for item in tf:
                name = item.name
                if (
                    not item.isfile()
                    or name.startswith(SITE)
                    or "/ensurepip/" in name
                    or "/__pycache__/" in name
                    or name.endswith((".pyc", ".pyo"))
                ):
                    continue
                if name == "python/bin/python3.12" or name.startswith(
                    ("python/lib/", "python/licenses/")
                ):
                    yield name, tf.extractfile(item).read()
    elif path.name.startswith("proxy_tools-"):
        with tarfile.open(path, "r:gz") as tf:
            for item in tf:
                name = item.name.partition("/")[2]
                if item.isfile() and name in ("proxy_tools/__init__.py", "PKG-INFO", "README.rst"):
                    if not name.startswith("proxy_tools/"):
                        name = "proxy_tools/" + name
                    yield SITE + name, tf.extractfile(item).read()
    elif path.suffix == ".whl":
        with ZipFile(path) as wheel:
            for member in wheel.infolist():
                name = member.filename
                if member.is_dir() or name.endswith((".dll", ".exe", ".pdb", ".pyc")):
                    continue
                check_path(name)
                if ".data/" in name:
                    loc, _, name = name.split(".data/", 1)[1].partition("/")
                    if loc not in ("purelib", "platlib"):
                        continue
                yield SITE + name, wheel.read(member)
    elif path.suffix == ".txt":
        yield "licenses/" + path.name, path.read_bytes()
    else:
        raise ValueError(path.name)


def native(data, target):
    osname, arch = target.split("-")
    if osname == "linux":
        return (
            data[:6] == b"\x7fELF\x02\x01"
            and int.from_bytes(data[18:20], "little") == {"amd64": 62, "arm64": 183}[arch]
        )
    expected = {"amd64": 0x01000007, "arm64": 0x0100000C}[arch]
    if data[:4] in (b"\xca\xfe\xba\xbe", b"\xca\xfe\xba\xbf"):
        width = 20 if data[3] == 190 else 32
        count = int.from_bytes(data[4:8], "big")
        return any(
            int.from_bytes(data[i : i + 4], "big") == expected
            for i in range(8, 8 + width * min(count, 10), width)
        )
    return data[:4] == b"\xcf\xfa\xed\xfe" and int.from_bytes(data[4:8], "little") == expected


def payload(target, sources, cache, offline):
    deps = LOCK["targets"][target]
    mac = target.startswith("darwin")
    files = {}
    for name in deps:
        for key, data in contents(fetch(name, cache, offline)):
            check_path(key)
            if key in files:
                raise ValueError("Duplicate resource " + key)
            if key == "python/bin/python3.12" or key.endswith((".dylib", ".so", ".so.1.0")):
                if not native(data, target):
                    raise ValueError("Architecture mismatch " + key)
            files[key] = data
    if "python/bin/python3.12" not in files or not any(
        k.startswith(SITE + "psutil/_psutil") for k in files
    ):
        raise ValueError("Incomplete runtime")
    for key in ("yaml", "certifi", "urllib3") + (
        ("AppKit", "WebKit", "objc", "webview", "proxy_tools") if mac else ()
    ):
        if SITE + key + "/__init__.py" not in files:
            raise ValueError("Missing module " + key)
    for key, data in sources.items():
        if key.startswith("src/nodescope/"):
            files[SITE + key[4:]] = data
    files["RUNTIME.json"] = json.dumps(
        {"target": target, "files": {k: LOCK["files"][k] for k in deps}}, indent=2
    ).encode()
    if mac:
        version = re.search(rb'__version__\s*=\s*"([\d.]+)', sources["src/nodescope/__init__.py"])[
            1
        ].decode()
        files = {"NodeScope.app/Contents/Resources/" + k: v for k, v in files.items()}
        files["NodeScope.app/Contents/MacOS/NodeScope"] = LAUNCH.replace(
            "@RES@", "/../Resources"
        ).encode()
        files["NodeScope.app/Contents/Info.plist"] = plistlib.dumps(
            {
                "CFBundleName": "NodeScope",
                "CFBundleDisplayName": "NodeScope",
                "CFBundleExecutable": "NodeScope",
                "CFBundleIdentifier": "local.nodescope.desktop",
                "CFBundleInfoDictionaryVersion": "6.0",
                "CFBundleVersion": "201",
                "CFBundleShortVersionString": version,
                "CFBundlePackageType": "APPL",
                "LSMinimumSystemVersion": "12.0",
                "NSHighResolutionCapable": True,
            }
        )
    else:
        files["NodeScope"] = LAUNCH.replace("@RES@", "").encode()
    for name in ("LICENSE", "README.md", "THIRD_PARTY.md", "SECURITY.md", "docs/posix.md"):
        files["START.md" if name.startswith("docs/") else name] = sources[name]
    return files


def build(target, files, out):
    mac = target.startswith("darwin")
    out.mkdir(exist_ok=True, parents=True)
    result = out / ("NodeScope-" + LABELS[target] + (".zip" if mac else ".tar.gz"))
    if result.exists():
        raise FileExistsError(result)

    def entries():
        for path, content in sorted(files.items()):
            check_path(path)
            mode = (
                0o755
                if path in ("NodeScope", "NodeScope.app/Contents/MacOS/NodeScope")
                or path.endswith(("bin/python3.12", ".so", ".dylib"))
                else 0o644
            )
            yield "NodeScope/" + path, mode, content

    with TemporaryDirectory(dir=out) as stage:
        dest = Path(stage) / result.name
        if mac:
            with ZipFile(dest, "x", compression=ZIP_DEFLATED) as z:
                for name, mode, data in entries():
                    info = ZipInfo(name, (2026, 1, 1, 0, 0, 0))
                    info.create_system = 3
                    info.external_attr = (0o100000 | mode) << 16
                    z.writestr(info, data, compress_type=ZIP_DEFLATED, compresslevel=6)
        else:
            with (
                dest.open("xb") as f,
                gzip.GzipFile(filename="", mode="wb", fileobj=f, mtime=0, compresslevel=6) as gz,
                tarfile.open(fileobj=gz, mode="w") as tf,
            ):
                for name, mode, data in entries():
                    info = tarfile.TarInfo(name)
                    info.mode = mode
                    info.size = len(data)
                    info.mtime = 1767225600
                    tf.addfile(info, io.BytesIO(data))
        dest.rename(result)
    print(hashlib.sha256(result.read_bytes()).hexdigest(), result, flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target", choices=list(LOCK["targets"]), action="append")
    parser.add_argument("--out", type=Path, default=ROOT / "dist")
    parser.add_argument("--cache", type=Path, default=ROOT / "build/runtime")
    parser.add_argument("--offline", action="store_true")
    args = parser.parse_args()
    sources = audited(ROOT)
    for target in args.target or list(LOCK["targets"]):
        build(target, payload(target, sources, args.cache, args.offline), args.out)


if __name__ == "__main__":
    main()
