"""One isolated, authenticated loopback session per active subscription node."""

from __future__ import annotations

import contextlib
import ipaddress
import json
import os
import secrets
import socket
import subprocess
import tempfile
import time

import psutil

from ..core.models import Problem
from ..platforms import host
from ..platforms.process import child_environment


def dns_settings(dns):
    # No imported DNS listener, fake IP pool, rules or strategy-group references.
    def clean(key):
        return [
            x for x in dns.get(key) or [] if isinstance(x, str) and "#" not in x and x != "system"
        ]

    upstream = clean("proxy-server-nameserver") or clean("nameserver")
    if not upstream:
        return {"enable": False}
    target = {
        "enable": True,
        "ipv6": bool(dns.get("ipv6")),
        "enhanced-mode": "redir-host",
        "nameserver": clean("nameserver") or upstream,
        "proxy-server-nameserver": upstream,
        "listen": "",
    }
    if clean("default-nameserver"):
        target["default-nameserver"] = clean("default-nameserver")
    return target


def free_ports(n):
    with contextlib.ExitStack() as stack:
        sockets = [stack.enter_context(socket.socket()) for _ in range(n)]
        for s in sockets:
            s.bind(("127.0.0.1", 0))
        return [s.getsockname()[1] for s in sockets]


class CoreError(Problem):
    pass


def core_config(profile, nodes, iface):
    ports = free_ports(len(nodes))
    password = secrets.token_hex(18)
    conf = {
        "mode": "rule",
        "log-level": "silent",
        "allow-lan": False,
        "tun": {"enable": False},
        "geo-auto-update": False,
        "dns": dns_settings(profile.dns),
        "ipv6": True,
        "tcp-concurrent": True,
        "listeners": [],
        "proxies": [],
        "rules": ["MATCH,REJECT"],
    }
    if iface:
        conf["interface-name"] = iface
        # Avoid attempting AAAA destinations on an IPv4-only uplink.
        ipv6 = any(
            a.family == socket.AF_INET6 and ipaddress.ip_address(a.address.split("%")[0]).is_global
            for a in psutil.net_if_addrs().get(iface, [])
        )
        if not ipv6:
            conf["ipv6"] = conf["dns"]["ipv6"] = False
    by_name = {n.config["name"]: n for n in profile.nodes}
    included = set()

    def include(n, chain):
        if n.id in chain:
            raise CoreError("节点存在循环代理依赖")
        if n.id in included:
            return
        entry = dict(n.config, name=f"node{n.id}")
        via = entry.get("dialer-proxy")
        if via and via != "DIRECT":
            if via not in by_name:
                raise CoreError("此节点依靠未加载的前置代理或策略组")
            include(by_name[via], chain | {n.id})
            entry["dialer-proxy"] = f"node{by_name[via].id}"
        conf["proxies"].append(entry)
        included.add(n.id)

    mapping = {}
    for n, port in zip(nodes, ports):
        include(n, set())
        conf["listeners"].append(
            {
                "type": "http",
                "listen": "127.0.0.1",
                "name": f"in{n.id}",
                "port": port,
                "proxy": f"node{n.id}",
                "users": [{"username": "local", "password": password}],
            }
        )
        mapping[n.id] = f"http://local:{password}@127.0.0.1:{port}"
    return conf, mapping, ports


@contextlib.contextmanager
def isolated_core(profile, nodes, iface, cancel):
    conf, mapping, ports = core_config(profile, nodes, iface)
    with tempfile.TemporaryDirectory(prefix="NodeScope-", ignore_cleanup_errors=True) as home:
        env = child_environment()
        try:
            proc = subprocess.Popen(
                [str(profile.core), "-d", home, "-f", "-"],
                stdin=subprocess.PIPE,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                cwd=home,
                env=env,
                start_new_session=os.name == "posix",
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except OSError:
            raise Problem("无法启动独立 Mihomo 内核。请确认 Clash Verge 安装完整。") from None
        close_job = None
        try:
            close_job = host.child_job(proc)
            try:
                with proc.stdin:
                    proc.stdin.write(json.dumps(conf, ensure_ascii=False).encode("utf-8"))
            except (OSError, TypeError, ValueError):
                raise CoreError("内核无法读取节点参数") from None
            deadline = time.monotonic() + 8
            pending = set(ports)
            while pending and not cancel.is_set():
                if proc.poll() is not None or time.monotonic() > deadline:
                    raise CoreError("内核未能加载节点参数或本地端口")
                for port in list(pending):
                    try:
                        with socket.create_connection(("127.0.0.1", port), 0.08):
                            pending.remove(port)
                    except OSError:
                        break
                if pending:
                    cancel.wait(0.06)
            yield mapping
        finally:
            if proc.poll() is None:
                proc.terminate()
            if close_job:
                close_job()
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
