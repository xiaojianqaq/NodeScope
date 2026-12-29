"""Pinned local Windows resources. Only the selected checks are materialized."""

from __future__ import annotations

import ctypes
import hashlib
import io
import json
import os
import stat
import sys
import threading
from functools import lru_cache
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZipFile

from ..core.models import Problem
from ..paths import data_home

# SHA-256 of a canonical, sorted {relative_path: sha256} index of the tested
# Linux runner, kernel, QEMU, all of its dependent DLLs and firmware.
INDEX_SHA256 = "e16d7c78178d3f617fc330d5a78f095ac259e38f30f77b394c32d143535eaf21"
INDEX_ID = 451
RUNTIME_ID = 452
NATIVE = {
    "securityCheck": 453,
    "UnlockTests": 454,
    "speedtest": 455,
    "portchecker": 456,
    "basics": 457,
    "backtrace": 458,
    "nt3": 459,
}
_LOCK = threading.Lock()


def _resource(number, limit):
    """Read RT_RCDATA from the current executable, never from a neighboring file."""
    if sys.platform != "win32" or not getattr(sys, "frozen", False):
        return None
    win = ctypes.WinDLL("kernel32", use_last_error=True)
    ptr = ctypes.c_void_p
    win.FindResourceW.argtypes = (ptr, ptr, ptr)
    win.FindResourceW.restype = ptr
    win.SizeofResource.argtypes = (ptr, ptr)
    win.SizeofResource.restype = ctypes.c_uint32
    win.LoadResource.argtypes = (ptr, ptr)
    win.LoadResource.restype = ptr
    win.LockResource.argtypes = (ptr,)
    win.LockResource.restype = ptr
    info = win.FindResourceW(None, number, 10)
    if not info:
        return None
    size = win.SizeofResource(None, info)
    memory = win.LoadResource(None, info)
    address = memory and win.LockResource(memory)
    if not address or not 0 < size <= limit:
        raise Problem("内置组件资源不完整，请重新获取完整的自动安装版。")
    return ctypes.string_at(address, size)


@lru_cache(maxsize=1)
def _index():
    raw = _resource(INDEX_ID, 64 * 1024)
    if raw is None:
        return {}
    if hashlib.sha256(raw).hexdigest() != INDEX_SHA256:
        raise Problem("内置运行环境清单校验失败。")
    return json.loads(raw)


def included():
    return bool(_index())


def runtime_dir():
    return data_home() / "security-vm" / INDEX_SHA256[:16]


def _archive(number):
    raw = _resource(number, 150 * 1024 * 1024)
    if not raw:
        raise Problem("内置组件缺失，请重新获取完整的自动安装版。")
    return ZipFile(io.BytesIO(raw))


def native(name, filename, limit):
    try:
        with _archive(NATIVE[name]) as archive:
            if archive.namelist() != [filename]:
                raise Problem("内置组件文件名不匹配。")
            with archive.open(filename) as src:
                return src.read(limit + 1)
    except (OSError, BadZipFile, EOFError, RuntimeError, ValueError) as exc:
        raise Problem(f"无法解压内置 {name}，请检查自动安装版文件。") from exc


def _redirected(path):
    attrs = path.lstat()
    return stat.S_ISLNK(attrs.st_mode) or bool(
        getattr(attrs, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    )


@lru_cache(maxsize=300)
def _digest(path, identity):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _verify(root, pins):
    for folder in (root.parent, root, root / "emulator", root / "emulator/share"):
        if _redirected(folder) or not folder.is_dir():
            raise Problem("风控运行目录存在重定向，已拒绝加载。")
    if {p.relative_to(root).as_posix() for p in root.rglob("*")} != (
        set(pins) | {"emulator", "emulator/share"}
    ):
        raise Problem("风控运行目录文件不完整或含有额外文件，已停止检测。")
    for name, digest in pins.items():
        file = root / name
        meta = file.lstat()
        if (
            not stat.S_ISREG(meta.st_mode)
            or _redirected(file)
            or _digest(file, (meta.st_ino, meta.st_size, meta.st_mtime_ns, meta.st_ctime_ns))
            != digest
        ):
            raise Problem("风控运行文件校验失败，已拒绝运行。")


def _unpack(stage, pins):
    with _archive(RUNTIME_ID) as archive:
        if sorted(archive.namelist()) != sorted(pins):
            raise Problem("内置风控运行文件与清单不符。")
        # Only paths from the digest-pinned index are ever used as destinations.
        budget = 256 * 1024 * 1024
        for name, expected in pins.items():
            target = stage / name
            target.parent.mkdir(exist_ok=True, parents=True)
            digest = hashlib.sha256()
            with archive.open(name) as inp, target.open("xb") as out:
                while chunk := inp.read(1024 * 1024):
                    budget -= len(chunk)
                    if budget < 0:
                        raise Problem("内置运行环境超出大小限制。")
                    digest.update(chunk)
                    out.write(chunk)
            if digest.hexdigest() != expected:
                raise Problem("内置风控文件校验失败，已取消安装。")


def ensure_runtime() -> Path:
    pins = _index()
    if not pins:
        raise Problem("此版本未内置逐节点风控运行环境。")
    root = runtime_dir()
    try:
        with _LOCK:
            root.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            if _redirected(root.parent):
                raise Problem("风控安装目录存在重定向。")
            if not os.path.lexists(root):
                with TemporaryDirectory(dir=root.parent, prefix=".prepare-") as tmp:
                    staged = Path(tmp) / "runtime"
                    _unpack(staged, pins)
                    try:
                        staged.rename(root)
                    except OSError:
                        # A second desktop instance may have published its copy.
                        if not root.exists():
                            raise
            _verify(root, pins)
        return root
    except (OSError, BadZipFile, EOFError, ValueError) as exc:
        raise Problem("无法自动准备风控环境，请检查磁盘空间、文件完整性和目录权限。") from exc
