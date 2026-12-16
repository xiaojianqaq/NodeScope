"""Explicit configuration only until native discovery and TUN support are verified."""

from ..core.models import Problem

gui = None


def discovery():
    # Use only NODESCOPE_VERGE_HOME and NODESCOPE_CORE. Do not run a binary from cwd.
    return [], [], ["verge-mihomo", "verge-mihomo-alpha", "mihomo"]


def physical_interface():
    # Empty triggers a safe refusal for isolated scans on TUN.
    return ""


def child_job(proc):
    # The caller still terminates and waits for its own process in finally.
    return None


def trace(name, server, stop, execute):
    raise Problem("当前系统尚未适配入口路由检测。")


def open_folder(folder):
    raise OSError("No native folder integration on this platform")
