"""Build the regular desktop app or the local edition with all verified tools."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]


def offline_resources(build, runtime, components):
    sys.path.insert(0, str(ROOT / "src"))
    from nodescope.components import bundle, registry

    if set(bundle.NATIVE) != set(registry.names()):
        raise ValueError("The offline build must include every registered tool")
    ids = [bundle.INDEX_ID, bundle.RUNTIME_ID, *bundle.NATIVE.values()]
    if len(ids) != len(set(ids)):
        raise ValueError("Duplicate Windows resource ID")

    def sha(path):
        if path.is_symlink() or not path.is_file():
            raise ValueError("Expected a regular file")
        with path.open("rb") as file:
            return hashlib.file_digest(file, "sha256").hexdigest()

    def pack(target, files, pins):
        with ZipFile(target, "w") as archive:
            for name, path in sorted(files.items()):
                body = path.read_bytes()
                if hashlib.sha256(body).hexdigest() != pins[name]:
                    raise ValueError("Unexpected component digest")
                archive.writestr(ZipInfo(name), body, compress_type=ZIP_DEFLATED, compresslevel=5)

    runtime = runtime.resolve(strict=True)
    paths = {p.relative_to(runtime).as_posix(): p for p in runtime.rglob("*") if p.is_file()}
    pins = {name: sha(path) for name, path in paths.items()}
    index = json.dumps(pins, sort_keys=True, separators=(",", ":")).encode()
    if hashlib.sha256(index).hexdigest() != bundle.INDEX_SHA256:
        raise ValueError("Unrecognized runtime directory. Check all dependencies and firmware.")

    resources = {}
    resources[bundle.INDEX_ID] = build / "security-index.json"
    resources[bundle.INDEX_ID].write_bytes(index)
    for name, number in bundle.NATIVE.items():
        spec = registry.artifact(name, "windows-amd64")
        binary = components / spec.file
        if sha(binary) != spec.sha256:
            raise ValueError("Unexpected component digest for " + name)
        resources[number] = build / (name + ".zip")
        pack(resources[number], {spec.file: binary}, {spec.file: spec.sha256})
    resources[bundle.RUNTIME_ID] = build / "security-runtime.zip"
    pack(resources[bundle.RUNTIME_ID], paths, pins)
    return resources


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "dist")
    parser.add_argument(
        "--security-runtime", type=Path, help="Verified VM payload for local builds"
    )
    parser.add_argument("--offline-components", type=Path, help="Verified native tools directory")
    args = parser.parse_args()
    if sys.platform != "win32":
        parser.error("Run this build on Windows")
    if bool(args.security_runtime) != bool(args.offline_components):
        parser.error("Both --security-runtime and --offline-components are required")
    offline = args.security_runtime is not None
    build = ROOT / "build" / ("windows-full" if offline else "windows")
    build.mkdir(exist_ok=True, parents=True)
    env = dict(os.environ, PYINSTALLER_CONFIG_DIR=str(build / "cache"))
    src = ROOT / "src"
    entry = build / "entry.py"
    entry.write_text("from nodescope.cli import main\nraise SystemExit(main())\n", encoding="utf8")
    command = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--onefile",
        "--windowed",
        "--noupx",
        "--name",
        "NodeScope-Full" if offline else "NodeScope",
        "--distpath",
        str(args.output.resolve()),
        "--workpath",
        str(build / "work"),
        "--specpath",
        str(build),
        "--paths",
        str(src),
        "--collect-data",
        "webview",
        "--collect-binaries",
        "webview",
        "--collect-all",
        "clr_loader",
        "--collect-all",
        "pythonnet",
        "--hidden-import",
        "webview.platforms.edgechromium",
        "--hidden-import",
        "webview.platforms.winforms",
        "--hidden-import",
        "yaml._yaml",
        "--hidden-import",
        "_cffi_backend",
    ]
    if offline:
        resources = offline_resources(build, args.security_runtime, args.offline_components)
        for number, path in resources.items():
            command.extend(["--resource", f"{path},10,{number},0"])
    # The standard build continues to include only the UI and public manifest.
    for resource in (
        "assets/region.css",
        "assets/region.js",
        "assets/region.html",
        "components/manifest.json",
    ):
        path = src / "nodescope" / resource
        command.extend(["--add-data", f"{path}{os.pathsep}nodescope/{path.parent.name}"])
    for module in (
        "PyQt5",
        "PyQt6",
        "PySide6",
        "PySide2",
        "tkinter",
        "wx",
        "numpy",
        "scipy",
        "pandas",
        "matplotlib",
        "IPython",
        "notebook",
        "pytest",
        "lxml",
        "PIL",
    ):
        command.extend(["--exclude-module", module])
    subprocess.run([*command, str(entry)], cwd=ROOT, env=env, check=True)


if __name__ == "__main__":
    main()
