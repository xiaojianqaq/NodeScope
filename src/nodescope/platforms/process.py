"""Run short-lived children with bounded time and a private working directory."""

import os
import subprocess
import tempfile
import time

from ..core.models import Problem
from . import host


def child_environment():
    # Keep OS essentials, not ambient proxies, app overrides or unrelated credentials.
    allow = {
        "SYSTEMROOT",
        "WINDIR",
        "COMSPEC",
        "TEMP",
        "TMP",
        "TMPDIR",
        "USERPROFILE",
        "LOCALAPPDATA",
        "APPDATA",
        "PROGRAMDATA",
        "PROGRAMFILES",
        "HOMEDRIVE",
        "HOMEPATH",
        "HOME",
        "PATH",
        "LANG",
        "LC_ALL",
        "LC_CTYPE",
        "TZ",
        "PATHEXT",
        "SYSTEMDRIVE",
        "NUMBER_OF_PROCESSORS",
    }
    return {k: v for k, v in os.environ.items() if k.upper() in allow}


def execute(exe, args, stop, limit, encoding="utf8"):
    if stop.is_set():
        raise Problem("已停止")
    env = child_environment()
    with tempfile.TemporaryDirectory(prefix="NodeScope-", ignore_cleanup_errors=True) as cwd:
        p = subprocess.Popen(
            [str(exe), *args],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            cwd=cwd,
            env=env,
            start_new_session=os.name == "posix",
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        close = host.child_job(p)
        until = time.monotonic() + limit
        try:
            while not stop.is_set() and time.monotonic() < until:
                try:
                    out, err = p.communicate(timeout=0.3)
                    return (
                        p.returncode,
                        out.decode(encoding, "replace"),
                        err.decode(encoding, "replace"),
                    )
                except subprocess.TimeoutExpired:
                    continue
            raise Problem("已停止" if stop.is_set() else "组件超时")
        finally:
            if close:
                close()
            if p.poll() is None:
                p.kill()
            p.communicate()
