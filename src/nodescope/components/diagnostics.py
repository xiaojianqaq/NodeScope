"""Local-only diagnostics and OS-specific tracing to one ingress."""

from ..core.catalog import MODULES
from ..core.models import Problem
from ..platforms import host
from ..platforms.process import execute
from .registry import component
from .sanitize import clean


def trace_label(name):
    return getattr(host, "TRACE_LABELS", {}).get(name, name)


def trace(name, server, stop):
    return clean(host.trace(name, server, stop, execute), 36000)


def diagnostics(name, families, stop, location="GZ", nearby=True):
    """These tools cannot target a Clash subscription node. Keep them separate."""
    if name not in MODULES:
        raise Problem("不支持的组件")
    path = component(name)
    version = "both" if len(families) == 2 else "ipv" + str(families[0])
    location = location if location in {"GZ", "BJ", "SH", "CD", "ALL"} else "GZ"
    args = {
        "basics": [["-l", "zh"]],
        "portchecker": [[]],
        "securityCheck": [["-c", version, "-e", "yes", "-l", "zh"]],
        "speedtest": [["-m", "origin", "-l", "zh"] + (["-nearby", "-num", "1"] if nearby else [])],
        "backtrace": [["-ipv6"] if v == 6 else [] for v in families],
        "nt3": [["-c", version, "-l", "zh", "-loc", location]],
    }[name]
    parts = []
    for cmd in args:
        rc, data, err = execute(path, cmd, stop, 360 if name in ("speedtest", "nt3") else 120)
        if rc or not data.strip():
            raise Problem(MODULES[name] + "未完成，返回码 " + str(rc))
        parts.append(clean(data, 64000))
    return "\n\n".join(parts)
