"""macOS support for Clash Verge application bundles and scoped routes."""

from __future__ import annotations

import subprocess
from pathlib import Path

from . import unix
from .unix import child_job as child_job
from .unix import trace as trace

gui = "cocoa"
TRACE_LABELS = unix.TRACE_LABELS


def discovery():
    home = Path.home()
    support = home / "Library" / "Application Support"
    locations = [support / key for key in unix.IDS]
    dirs = []
    for root in [Path("/Applications"), home / "Applications"]:
        for app in ["Clash Verge.app", "Clash Verge Rev.app", "Clash Verge Rev Alpha.app"]:
            bundle = root / app / "Contents"
            dirs.extend([bundle / "MacOS", bundle / "Resources"])
    dirs.extend([Path("/opt/homebrew/bin"), Path("/usr/local/bin")])
    return locations, dirs, list(unix.CORE_NAMES)


def default_routes(text: str):
    """The Netif column moves between Darwin releases. Read it from the header."""
    index = None
    for line in text.splitlines():
        parts = line.split()
        if "Netif" in parts and "Destination" in parts:
            index = parts.index("Netif")
            continue
        if index is None or len(parts) <= index or parts[0] not in ("default", "0.0.0.0/0"):
            continue
        flags = parts[2]
        if "U" not in flags or "R" in flags or "B" in flags:
            continue
        # Prefer the unscoped route, but keep scoped physical routes behind a TUN.
        yield int("I" in flags), parts[index]


def physical_interface():
    candidates = unix.usable_interfaces()
    try:
        table = subprocess.check_output(
            ["/usr/sbin/netstat", "-rn", "-f", "inet"],
            timeout=4,
            text=True,
            stderr=subprocess.DEVNULL,
        )
    except (OSError, subprocess.SubprocessError):
        table = ""
    return unix.choose_route(default_routes(table), candidates)


def open_folder(folder):
    unix.open_with("open", folder)
