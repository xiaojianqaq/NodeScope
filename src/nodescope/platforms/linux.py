"""Linux XDG discovery and read-only physical route selection."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

from . import unix
from .unix import child_job as child_job
from .unix import trace as trace

gui = "gtk"
TRACE_LABELS = unix.TRACE_LABELS


def _xdg(name, default):
    base = Path(os.getenv(name) or "")
    return base if base.is_absolute() else default


def discovery():
    home = Path.home()
    roots = [
        _xdg("XDG_DATA_HOME", home / ".local/share"),
        home / ".local/share",
        _xdg("XDG_CONFIG_HOME", home / ".config"),
        home / ".config",
    ]
    locations = [root / key for root in dict.fromkeys(roots) for key in unix.IDS]
    for key in unix.IDS:
        locations.extend(
            [home / ".var/app" / key / "data" / key, home / ".var/app" / key / "config" / key]
        )
    dirs = [
        Path(p)
        for p in (
            "/usr/bin",
            "/usr/lib/clash-verge",
            "/usr/lib/clash-verge-rev",
            "/opt/clash-verge",
            "/opt/Clash Verge",
            "/usr/local/bin",
            "/app/bin",
        )
    ]
    dirs.append(home / ".local/bin")
    return locations, dirs, list(unix.CORE_NAMES)


def proc_routes(text: str):
    for line in text.splitlines():
        parts = line.split()
        if len(parts) < 8 or parts[1] != "00000000" or parts[7] != "00000000":
            continue
        try:
            flags = int(parts[3], 16)
            cost = int(parts[6])
        except ValueError:
            continue
        if flags & 1 and not flags & 0x200 and cost >= 0:
            yield cost, parts[0]


def ip_routes(text: str):
    for line in text.splitlines():
        fields = line.split()
        if fields[:1] != ["default"] or "dev" not in fields or "linkdown" in fields:
            continue
        try:
            cost = int(fields[fields.index("metric") + 1]) if "metric" in fields else 0
            yield cost, fields[fields.index("dev") + 1]
        except (IndexError, ValueError):
            continue


def physical_interface():
    candidates = unix.usable_interfaces()
    try:
        rows = list(
            proc_routes(Path("/proc/net/route").read_text(encoding="ascii", errors="replace"))
        )
    except OSError:
        rows = []
    if not rows and (ip := unix.executable("ip")):
        try:
            output = subprocess.check_output(
                [str(ip), "-4", "route", "show", "table", "main", "default"],
                timeout=4,
                stderr=subprocess.DEVNULL,
                text=True,
            )
            rows = list(ip_routes(output))
        except (subprocess.SubprocessError, OSError):
            pass
    return unix.choose_route(rows, candidates)


def open_folder(folder):
    unix.open_with("xdg-open", folder)
