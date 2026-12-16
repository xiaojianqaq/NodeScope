"""Windows native integration. Imported only when sys.platform == 'win32'."""

import ctypes
import ipaddress
import os
import re
import socket
import subprocess
from ctypes import wintypes
from pathlib import Path

import psutil

from ..core.models import Problem

gui = "edgechromium"


def discovery():
    roaming = Path(os.environ.get("APPDATA", Path.home() / "AppData/Roaming"))
    locations = [
        roaming / n
        for n in (
            "io.github.clash-verge-rev.clash-verge-rev",
            "io.github.zy.clash-verge",
            "clash-verge",
        )
    ]
    dirs = [Path(os.environ.get("ProgramFiles", "C:/Program Files")) / "Clash Verge"]
    if os.environ.get("LOCALAPPDATA"):
        dirs.append(Path(os.environ["LOCALAPPDATA"]) / "Programs/Clash Verge")
    for proc in psutil.process_iter(["name", "exe"]):
        if (proc.info["name"] or "").lower() == "clash-verge.exe" and proc.info["exe"]:
            dirs.insert(0, Path(proc.info["exe"]).parent)
    for home in dirs:
        locations.extend([home / "data", home / ".config", home / "resources/data"])
    return locations, dirs, ["verge-mihomo.exe", "verge-mihomo-alpha.exe", "mihomo.exe"]


def open_folder(folder):
    os.startfile(str(folder))


def physical_interface():
    # On Windows the Clash TUN route often has metric 0. Use the original
    # IPv4 default gateway for the isolated core; do not touch the route table.
    if os.name != "nt":
        return ""
    try:
        route = Path(os.environ["SystemRoot"]) / "System32/route.exe"
        lines = subprocess.check_output(
            [str(route), "PRINT", "-4"], timeout=4, creationflags=0x08000000
        ).splitlines()
        adapters = {
            a.address: name
            for name, addrs in psutil.net_if_addrs().items()
            for a in addrs
            if a.family == socket.AF_INET
        }
        routes = []
        for line in lines:
            cols = line.split()
            if len(cols) < 5 or cols[:2] != [b"0.0.0.0", b"0.0.0.0"] or not cols[-1].isdigit():
                continue
            addr = cols[-2].decode("ascii", "ignore")
            name = adapters.get(addr)
            if not name or re.search(r"^(meta|mihomo|clash|utun|wintun|tun\d*)$", name, re.I):
                continue
            if ipaddress.ip_address(addr) in ipaddress.ip_network("198.18.0.0/15"):
                continue
            routes.append((int(cols[-1]), name))
        return min(routes)[1] if routes else ""
    except (KeyError, ValueError, OSError, subprocess.SubprocessError):
        return ""


def child_job(proc):
    """Close a Windows job handle on exit so even a crash reaps this one core."""
    if os.name != "nt":
        return None
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    handle = wintypes.HANDLE
    k.CreateJobObjectW.restype = handle
    k.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
    k.SetInformationJobObject.argtypes = [handle, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    k.AssignProcessToJobObject.argtypes = [handle, handle]
    k.CloseHandle.argtypes = [handle]
    job = k.CreateJobObjectW(None, None)
    if not job:
        return None
    # JOBOBJECT_EXTENDED_LIMIT_INFORMATION, BasicLimitInformation.LimitFlags
    info = ctypes.create_string_buffer(144 if ctypes.sizeof(ctypes.c_void_p) == 8 else 112)
    ctypes.c_uint32.from_buffer(info, 16).value = 0x2000
    if not (
        k.SetInformationJobObject(job, 9, info, len(info))
        and k.AssignProcessToJobObject(job, handle(int(proc._handle)))
    ):
        k.CloseHandle(job)
        return None
    return lambda: k.CloseHandle(job)


def trace(name, server, stop, execute):
    if name not in ("tracert", "pathping"):
        raise Problem("未知路由工具")
    target = str(server or "").strip("[] ")
    try:
        ip = ipaddress.ip_address(target)
        if not ip.is_global or ip.is_multicast:
            raise Problem("仅跟踪公共节点入口")
    except ValueError:
        if not re.fullmatch(r"(?i)(?:[a-z0-9][a-z0-9-]{0,62}\.)+[a-z]{2,63}", target):
            raise Problem("此入口地址不支持路由检测")
    path = Path(os.environ["SystemRoot"]) / "System32" / (name + ".exe")
    args = (
        ["-d", "-h", "24", "-w", "650"]
        if name == "tracert"
        else ["-n", "-h", "20", "-q", "4", "-p", "150", "-w", "650"]
    )
    enc = "cp" + str(ctypes.windll.kernel32.GetOEMCP())
    rc, data, _ = execute(path, args + [target], stop, 125, enc)
    return data or "本机路由工具未返回数据"
