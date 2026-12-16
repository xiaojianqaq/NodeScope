"""Choose the host once. Never import Win32 modules on other systems."""

import platform
import sys

if sys.platform == "win32":
    from . import windows as host
elif sys.platform == "darwin":
    from . import macos as host
elif sys.platform.startswith("linux"):
    from . import linux as host
else:
    from . import portable as host


def platform_key(system: str | None = None, machine: str | None = None) -> str:
    current = system or sys.platform
    os_name = {"win32": "windows", "darwin": "darwin", "linux": "linux"}.get(current, current)
    arch = (machine or platform.machine()).lower()
    arch = {"x86_64": "amd64", "x64": "amd64", "aarch64": "arm64"}.get(arch, arch)
    return f"{os_name}-{arch}"


__all__ = ["host", "platform_key"]
