"""Isolate the family at the CONNECT destination, not the local network adapter."""

from __future__ import annotations

import base64
import ipaddress
import re
import secrets
import select
import socket
import socketserver
import ssl
import threading
import time
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from contextlib import contextmanager
from urllib.parse import urlsplit

import certifi
import urllib3

_trust_lock = threading.Lock()
_trust = None


def trusted_context():
    """Load certifi once. No connection, key, DNS answer or cookie is shared."""
    global _trust
    with _trust_lock:
        if _trust is None:
            ctx = ssl.create_default_context(cafile=certifi.where())
            ctx.set_alpn_protocols(["http/1.1"])
            _trust = ctx
        return _trust


def proxy_pool(proxy):
    # The only shared resource is the verified root CA store. Each gateway
    # owns its connections. Proxy credentials go on CONNECT, never to a site.
    addr = urlsplit(proxy)
    if addr.scheme != "http" or addr.hostname != "127.0.0.1" or not addr.port:
        raise ValueError("Invalid local proxy")
    headers = {}
    if addr.username:
        headers = urllib3.make_headers(proxy_basic_auth=addr.username + ":" + (addr.password or ""))
    return urllib3.ProxyManager(
        "http://127.0.0.1:" + str(addr.port),
        proxy_headers=headers,
        ssl_context=trusted_context(),
        cert_reqs=ssl.CERT_REQUIRED,
        maxsize=8,
        num_pools=4,
        retries=False,
    )


def fetch(client, url, timeout, **kw):
    response = client.request(
        "GET",
        url,
        timeout=urllib3.Timeout(total=timeout),
        redirect=False,
        retries=False,
        preload_content=False,
        **kw,
    )
    try:
        if response.status != 200:
            raise ValueError("HTTP")
        payload = response.read(32768, decode_content=True)
        if len(payload) >= 32768:
            raise ValueError("Oversized reply")
        return payload.decode("utf8", "replace")
    finally:
        response.close()
        response.release_conn()


def public_ip(value, family):
    try:
        ip = ipaddress.ip_address(value.strip())
        if (
            ip.version == family
            and ip.is_global
            and not ip.is_multicast
            and not getattr(ip, "ipv4_mapped", None)
        ):
            return str(ip)
    except ValueError:
        pass
    return ""


def web(proxy, url, timeout=6, **kw):
    with proxy_pool(proxy) as client:
        return fetch(client, url, timeout, **kw)


def echo(proxy, family, stop, timeout=6):
    """Only single-stack endpoints count. A failed echo does not imply no IPv6."""
    urls = [
        f"https://ipv{family}.icanhazip.com/",
        f"https://v{family}.ident.me/",
        "https://api6.ipify.org/" if family == 6 else "https://api.ipify.org/",
    ]
    empty = {"ip": "", "ms": None, "source": "回显未确认"}
    if stop.is_set():
        return empty

    def try_one(url):
        if stop.is_set():
            return None
        try:
            t = time.monotonic()
            addr = public_ip(web(proxy, url, timeout), family)
            if addr:
                return {
                    "ip": addr,
                    "ms": round((time.monotonic() - t) * 1000),
                    "source": urlsplit(url).hostname,
                }
        except Exception:
            pass
        return None

    # Give the primary a head start. If it is slow, try the two fallbacks
    # together instead of waiting for three sequential timeouts. No direct retry.
    pool = ThreadPoolExecutor(3, thread_name_prefix="echo")
    try:
        pending = {pool.submit(try_one, urls[0])}
        launch_at = time.monotonic() + min(1.8, timeout * 0.45)
        fallback = False
        while not stop.is_set():
            if not fallback and (not pending or time.monotonic() >= launch_at):
                pending.update(pool.submit(try_one, url) for url in urls[1:])
                fallback = True
            if not pending:
                break
            done, pending = wait(pending, 0.12, return_when=FIRST_COMPLETED)
            for job in done:
                result = job.result()
                if result and not stop.is_set():
                    return result
        return empty
    finally:
        pool.shutdown(wait=False, cancel_futures=True)


class DNS:
    """Small, per-node cache. Resolve through this node. Never fall back to local DNS."""

    def __init__(self, proxy):
        self.proxy = proxy
        self.lock = threading.Lock()
        self.cache = {}
        self.locks = {}
        self.http = proxy_pool(proxy)

    def resolve(self, host, family):
        import json

        if public_ip(host, family):
            return [host]
        if not re.fullmatch(r"[A-Za-z0-9._-]{1,253}", host) or not re.search("[A-Za-z]", host):
            return []
        key = (host.lower(), family)
        with self.lock:
            lock = self.locks.setdefault(key, threading.Lock())
        with lock:
            if key in self.cache and time.monotonic() < self.cache[key][0]:
                return self.cache[key][1]
            for url in ("https://cloudflare-dns.com/dns-query", "https://dns.google/resolve"):
                try:
                    code = 1 if family == 4 else 28
                    answer = json.loads(
                        fetch(
                            self.http,
                            url,
                            5,
                            headers={"Accept": "application/dns-json"},
                            fields={"name": host, "type": "AAAA" if family == 6 else "A"},
                        )
                    )
                    if answer.get("Status") != 0:
                        continue
                    found = [
                        public_ip(rr["data"], family)
                        for rr in answer.get("Answer", [])
                        if rr.get("type") == code
                    ]
                    ips = list(dict.fromkeys(x for x in found if x))
                    self.cache[key] = time.monotonic() + (45 if ips else 10), ips
                    return ips
                except Exception:
                    pass
            return []


def basic(auth):
    return b"Basic " + base64.b64encode(auth.encode("ascii"))


def header(sock):
    buf = b""
    while b"\r\n\r\n" not in buf:
        data = sock.recv(4096)
        if not data or len(buf) > 32768:
            raise OSError()
        buf += data
    return buf.split(b"\r\n\r\n", 1)


class Tunnel(socketserver.BaseRequestHandler):
    """No TLS interception. Only loopback, one temporary credential, ports 80/443."""

    def handle(self):
        here = self.request
        server = self.server
        here.settimeout(14)
        other = None
        connected = False
        try:
            head, initial = header(here)
            lines = head.split(b"\r\n")
            auth = next(
                (
                    x.partition(b":")[2].strip()
                    for x in lines[1:]
                    if x.lower().startswith(b"proxy-authorization:")
                ),
                b"",
            )
            if not secrets.compare_digest(auth, server.auth):
                here.sendall(
                    b'HTTP/1.1 407 Proxy Authentication Required\r\nProxy-Authenticate: Basic realm="Node"\r\n\r\n'
                )
                return
            method, target, version = lines[0].decode("ascii").split()
            connect = method == "CONNECT"
            dst = urlsplit("//" + target if connect else target)
            port = dst.port or (443 if connect else 80)
            if port not in {80, 443} or not dst.hostname or (not connect and dst.scheme != "http"):
                raise ValueError()
            host = dst.hostname
            if server.strict:
                # These names only resolve on their respective family; leaving their
                # resolution to the remote gives UT's short preflight a chance to complete.
                if host in (f"v{server.family}.ident.me", f"ipv{server.family}.icanhazip.com"):
                    addresses = [host]
                else:
                    addresses = server.dns.resolve(host, server.family)
            else:
                addresses = [host]
            if not addresses:
                server.failures.add(host)
            for addr in addresses[:2]:
                if server.stop.is_set():
                    return
                label = ("[" + addr + "]" if ":" in addr else addr) + ":" + str(port)
                try:
                    other = socket.create_connection(("127.0.0.1", server.upstream), timeout=7)
                    other.sendall(
                        ("CONNECT " + label + " HTTP/1.1\r\nHost: " + label + "\r\n").encode(
                            "ascii"
                        )
                        + b"Proxy-Authorization: "
                        + server.credential
                        + b"\r\n\r\n"
                    )
                    reply, extra = header(other)
                    if reply.split()[1] == b"200":
                        break
                except OSError:
                    pass
                if other:
                    other.close()
                    other = None
            if other is None:
                raise OSError()
            if connect:
                here.sendall(b"HTTP/1.1 200 Connection Established\r\n\r\n" + extra)
            else:
                path = (dst.path or "/") + ("?" + dst.query if dst.query else "")
                safe = [
                    x for x in lines[1:] if not x.lower().startswith((b"proxy-", b"connection:"))
                ]
                other.sendall(
                    f"{method} {path} {version}\r\n".encode("ascii")
                    + b"\r\n".join(safe)
                    + b"\r\nConnection: close\r\n\r\n"
                )
            if initial:
                other.sendall(initial)
            connected = True
            server.hosts.add(host)
            while not server.stop.is_set():
                ready, _, _ = select.select([here, other], [], [], 0.5)
                for src in ready:
                    chunk = src.recv(65536)
                    if not chunk:
                        return
                    (other if src is here else here).sendall(chunk)
        except Exception:
            if not connected:
                try:
                    here.sendall(b"HTTP/1.1 502 Bad Gateway\r\nConnection: close\r\n\r\n")
                except OSError:
                    pass
        finally:
            if other:
                other.close()


class Local(socketserver.ThreadingTCPServer):
    daemon_threads = True
    request_queue_size = 64

    def handle_error(self, request, client_address):
        pass


class Local6(Local):
    address_family = socket.AF_INET6


@contextmanager
def gateway(proxy, family, stop, strict=True, bind6=None):
    upstream = urlsplit(proxy)
    if upstream.hostname != "127.0.0.1" or not upstream.port:
        raise ValueError("Invalid upstream")
    if bind6 is None:
        bind6 = family == 6
    addr = "::1" if bind6 else "127.0.0.1"
    with (Local6 if bind6 else Local)((addr, 0), Tunnel) as server:
        server.stop = stop
        server.upstream = upstream.port
        server.credential = basic((upstream.username or "") + ":" + (upstream.password or ""))
        server.family = family
        server.strict = strict
        server.dns = DNS(proxy)
        server.hosts, server.failures = set(), set()
        password = secrets.token_hex(14)
        server.auth = basic("probe:" + password)
        host = "[::1]" if bind6 else addr
        server.url = f"http://probe:{password}@{host}:{server.server_address[1]}"
        thread = threading.Thread(target=server.serve_forever, args=(0.08,), daemon=True)
        thread.start()
        try:
            yield server
        finally:
            server.shutdown()
            thread.join(1)
            server.dns.http.clear()
