"""Locate runtime files outside the source tree. Lookups never create directories."""

from __future__ import annotations

import os
import sys
from pathlib import Path

from .core.models import Problem


def _override(key: str) -> Path | None:
    value = os.getenv(key)
    if not value:
        return None
    path = Path(value).expanduser()
    if not path.is_absolute():
        raise Problem(f"{key} 必须是绝对路径。")
    return path.resolve()


def data_home() -> Path:
    custom = _override("NODESCOPE_DATA_DIR")
    if custom:
        return custom
    if sys.platform == "win32":
        return Path(os.getenv("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / "NodeScope"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "NodeScope"
    xdg = Path(os.getenv("XDG_DATA_HOME") or "")
    return (xdg if xdg.is_absolute() else Path.home() / ".local" / "share") / "nodescope"


def component_home() -> Path:
    from .platforms import platform_key

    override = _override("NODESCOPE_COMPONENT_DIR")
    if override:
        return override
    base = data_home() / "components"
    return base if sys.platform == "win32" else base / platform_key()
