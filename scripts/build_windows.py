"""Build a Windows GUI executable with the embedded UI and no diagnostic binaries."""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "dist")
    args = parser.parse_args()
    if sys.platform != "win32":
        parser.error("Run this build on Windows")
    build = ROOT / "build" / "windows"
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
        "NodeScope",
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
    # Only these resources are shipped, independent of the runtime component directory.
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
