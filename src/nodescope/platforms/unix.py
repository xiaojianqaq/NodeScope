"""Common POSIX helpers. No changes to the host's routing table or proxy settings."""

from __future__ import annotations

import ipaddress
import os
import re
import signal
import socket
import subprocess
from pathlib import Path

import psutil

from ..core.models import Problem

IDS = ("io.github.clash-verge-rev.clash-verge-rev", "io.github.zy.clash-verge", "clash-verge")
CORE_NAMES = ("verge-mihomo", "verge-mihomo-alpha", "mihomo")
TRACE_LABELS = {"tracert": "traceroute", "pathping": "mtr"}
SYSTEM_BINS = (
    "/usr/bin",
    "/bin",
    "/usr/sbin",
    "/sbin",
    "/usr/local/bin",
    "/usr/local/sbin",
    "/opt/homebrew/bin",
    "/opt/homebrew/sbin",
)


def executable(name: str) -> Path | None:
    for root in SYSTEM_BINS:
        candidate = Path(root) / name
        if candidate.is_file() and os.access(candidate, os.X_OK):
            return candidate
    return None


def child_job(proc):
    """Popen starts this child in a new session, so its group belongs to this task."""
    pid = proc.pid

    def close():
        if pid > 1 and pid != os.getpgrp():
            try:
                os.killpg(pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                pass

    return close


def usable_interfaces() -> set[str]:
    try:
        states = psutil.net_if_stats()
        addresses = psutil.net_if_addrs()
    except (OSError, psutil.Error):
        return set()
    candidates = set()
    for name, state in states.items():
        if not state.isup or re.match(
            r"(?i)^(?:lo\d*$|utun|tun|tap|tailscale|wg\d|docker|br-|veth|virbr|awdl|llw|clash|mihomo|meta|feth|ipsec|zt[a-z0-9]{5})",
            name,
        ):
            continue
        if (Path("/sys/class/net") / name / "tun_flags").exists():
            continue
        for entry in addresses.get(name, []):
            if entry.family != socket.AF_INET:
                continue
            try:
                ip = ipaddress.IPv4Address(entry.address)
            except ValueError:
                continue
            if not (
                ip.is_loopback
                or ip.is_link_local
                or ip.is_unspecified
                or ip in ipaddress.ip_network("198.18.0.0/15")
            ):
                candidates.add(name)
                break
    return candidates


def choose_route(rows, candidates: set[str]) -> str:
    manual = os.getenv("NODESCOPE_INTERFACE")
    if manual:
        if manual not in candidates:
            raise Problem("指定的 NODESCOPE_INTERFACE 未启用或属于虚拟接口。")
        return manual
    eligible = [(cost, n) for cost, n in rows if n in candidates]
    if not eligible:
        return ""
    lowest = min(cost for cost, _ in eligible)
    best = {n for cost, n in eligible if cost == lowest}
    return best.pop() if len(best) == 1 else ""


def open_with(tool, folder):
    command = executable(tool)
    if command is None:
        raise OSError("Folder opener not available")
    subprocess.Popen(
        [str(command), str(folder.resolve())],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )


def trace(name, server, stop, execute):
    """Map the two existing UI choices to native tools. Never elevate privileges."""
    if name not in ("tracert", "pathping"):
        raise Problem("未知路由工具")
    target = str(server or "").strip("[] ")
    try:
        ip = ipaddress.ip_address(target)
    except ValueError:
        if len(target) > 253 or not re.fullmatch(
            r"(?i)(?:[a-z0-9][a-z0-9-]{0,62}\.)+[a-z]{2,63}", target
        ):
            raise Problem("此入口地址不支持路由检测")
        ipv6 = False
    else:
        if not ip.is_global or ip.is_multicast or "%" in target:
            raise Problem("仅跟踪公共节点入口")
        ipv6 = ip.version == 6
    if name == "pathping":
        tool = "mtr"
        args = ["-n", "-r", "-c", "4", "-m", "20"]
        if ipv6:
            args.append("-6")
    else:
        tool = "traceroute6" if ipv6 else "traceroute"
        args = ["-n", "-m", "24", "-q", "1", "-w", "2"]
        if ipv6 and executable(tool) is None:
            tool = "traceroute"
            args.insert(0, "-6")
    path = executable(tool)
    if path is None:
        raise Problem(f"本机未安装 {tool}，已跳过此项。")
    rc, data, _ = execute(path, [*args, target], stop, 125)
    if rc or not data.strip():
        raise Problem(f"{tool} 未完成，请检查工具是否可用及当前用户权限。")
    return data
