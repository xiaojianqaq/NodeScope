"""Digest-pinned tools. Only explicit installation and selected scans may install."""

from __future__ import annotations

import hashlib
import json
import os
import re
import ssl
from dataclasses import dataclass
from functools import lru_cache
from importlib.resources import files
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.request import urlopen

import certifi

from .. import components
from ..core.catalog import MODULES
from ..core.models import Problem
from ..paths import component_home
from ..platforms import platform_key
from . import bundle

MAX_BYTES = 35 * 1024 * 1024


@dataclass(frozen=True, slots=True)
class Artifact:
    file: str
    sha256: str
    url: str


def names() -> tuple[str, ...]:
    return ("UnlockTests", *MODULES)


@lru_cache
def _manifest():
    manifest = json.loads((files(components) / "manifest.json").read_text(encoding="utf-8"))
    if manifest["schema"] != 1:
        raise Problem("不支持的组件清单格式。")
    return manifest["targets"]


def artifact(name: str, target: str | None = None) -> Artifact:
    if name not in names():
        raise Problem("未知组件。")
    target = target or platform_key()
    item = _manifest().get(target, {}).get(name)
    if item is None:
        raise Problem(f"{target} 暂无 {name} 的已验证版本。")
    spec = Artifact(**item)
    if (
        not re.fullmatch(r"[A-Za-z0-9_-]+(?:\.exe)?", spec.file)
        or not re.fullmatch(r"[0-9a-f]{64}", spec.sha256)
        or not spec.url.startswith(f"https://github.com/oneclickvirt/{name}/releases/download/")
    ):
        raise Problem("组件清单无效。")
    return spec


def _matches(path: Path, spec: Artifact) -> bool:
    if path.is_symlink() or not path.is_file() or path.stat().st_size > MAX_BYTES:
        return False
    with path.open("rb") as src:
        return hashlib.file_digest(src, "sha256").hexdigest() == spec.sha256


def component(name: str) -> Path:
    """Resolve only the configured directory. Never use cwd, PATH or a build cache."""
    spec = artifact(name)
    path = component_home() / spec.file
    try:
        if not path.exists():
            raise Problem(
                f"{name} 未安装。请在「检测设置」安装，或运行 nodescope --install {name}。"
            )
        if not _matches(path, spec):
            raise Problem(f"{name} 校验失败，已拒绝运行。")
        if not os.access(path, os.X_OK):
            raise Problem(f"{name} 缺少执行权限。")
        return path
    except OSError:
        raise Problem(f"{name} 无法读取，已拒绝运行。") from None


def _read_source(spec: Artifact, source: Path | None) -> bytes:
    if source is not None:
        path = source / spec.file
        if path.is_symlink() or not path.is_file():
            raise Problem(f"未在指定目录找到常规文件 {spec.file}。")
        with path.open("rb") as f:
            return f.read(MAX_BYTES + 1)
    with urlopen(
        spec.url, timeout=60, context=ssl.create_default_context(cafile=certifi.where())
    ) as response:
        if not response.geturl().startswith("https://"):
            raise Problem("下载重定向未使用 HTTPS，已中止。")
        return response.read(MAX_BYTES + 1)


def install(name: str, source: Path | None = None) -> Path:
    """Prefer the embedded copy unless an explicit import source was specified."""
    spec = artifact(name)
    folder = component_home()
    path = folder / spec.file
    try:
        if path.exists() or path.is_symlink():
            return component(name)
        if source is None and name in bundle.NATIVE and bundle.included():
            payload = bundle.native(name, spec.file, MAX_BYTES)
        else:
            payload = _read_source(spec, source)
        if len(payload) > MAX_BYTES or hashlib.sha256(payload).hexdigest() != spec.sha256:
            raise Problem(f"{name} 与清单摘要不符，未安装。请核对上游版本。")
        folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        with TemporaryDirectory(dir=folder, prefix=".install-") as tmp:
            staged = Path(tmp) / spec.file
            staged.write_bytes(payload)
            staged.chmod(0o700)
            # Publish only a complete file. Both operations refuse an existing target.
            try:
                if os.name == "nt":
                    staged.rename(path)
                else:
                    os.link(staged, path)
            except FileExistsError:
                pass
        return component(name)
    except OSError:
        raise Problem(f"{name} 安装失败，请检查来源及目录权限。") from None


def prepare_for_scan(name: str) -> Path:
    """Only extract a bundled tool after its check is selected."""
    if name == "securityCheck" or (name in bundle.NATIVE and bundle.included()):
        return install(name)
    return component(name)
