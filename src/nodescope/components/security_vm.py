"""Run a pinned, stock Linux securityCheck in a fresh no-NIC VM per family."""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import secrets
import struct
import subprocess
import sys
from functools import lru_cache
from pathlib import Path

from ..core.models import Problem
from ..paths import data_home
from ..platforms import host
from ..platforms.process import child_environment
from . import bundle
from .security_hosts import HOSTS, IDENTITY

FRAME = struct.Struct("!cII")
PINS = {
    "emulator/qemu-system-x86_64.exe": "eb707cb52de285593b7c40f86276564520e238b492844e5ddd93b8b569f4240c",
    "vmlinuz-x86_64": "8ce908a8cb28d55adcacacf8a16609fa400e07a8826f0084ae5b13b8cb91b9ab",
    "runner.cpio.gz": "70a45402d512e92c40370b0e5e30d18a045ac744277862a958544eadb020ad19",
}


@lru_cache(maxsize=12)
def _digest(path, identity):
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def runtime_root():
    custom = os.environ.get("NODESCOPE_SECURITY_VM")
    if custom:
        return Path(custom)
    if bundle.included():
        return bundle.runtime_dir()
    base = Path(sys.executable).parent if getattr(sys, "frozen", False) else data_home()
    return base / "security-vm"


def embedded():
    return not os.environ.get("NODESCOPE_SECURITY_VM") and bundle.included()


def available():
    return sys.platform == "win32" and (embedded() or (runtime_root() / "runner.cpio.gz").is_file())


def runtime():
    if embedded():
        return bundle.ensure_runtime()
    root = runtime_root()
    if sys.platform != "win32" or not root.is_absolute():
        raise Problem("逐节点风控实验需要 Windows 版专用运行环境。")
    for filename, digest in PINS.items():
        target = root / filename
        try:
            stat = target.stat()
            if (
                target.is_symlink()
                or not target.is_file()
                or _digest(target, (stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns))
                != digest
            ):
                raise Problem("逐节点风控运行文件校验失败，已拒绝运行。")
        except OSError:
            raise Problem("缺少逐节点风控运行环境，请使用完整的 Windows 实验包。") from None
    return root


def arguments(root, port, nonce, family):
    if family not in (4, 6):
        raise Problem("无效地址族。")
    # Relative kernel paths also work under non-ASCII Windows directories.
    return [
        str(root / "emulator/qemu-system-x86_64.exe"),
        "-no-user-config",
        "-L",
        "share",
        "-accel",
        "tcg",
        "-m",
        "384M",
        "-smp",
        "2",
        "-nic",
        "none",
        "-display",
        "none",
        "-serial",
        "none",
        "-monitor",
        "none",
        "-no-reboot",
        "-machine",
        "pc",
        "-cpu",
        "max",
        "-kernel",
        "../vmlinuz-x86_64",
        "-initrd",
        "../runner.cpio.gz",
        "-append",
        f"quiet panic=1 rdinit=/init random.trust_cpu=on probe.family={family} probe.id={nonce}",
        "-device",
        "virtio-serial-pci",
        "-chardev",
        f"socket,id=wire,host=127.0.0.1,port={port},server=off",
        "-device",
        "virtserialport,chardev=wire,name=guestlink",
    ]


def destination(body):
    if len(body) != 3:
        raise ValueError("Invalid guest request")
    index, port = struct.unpack("!BH", body)
    if not 2 <= index < len(HOSTS) + 2 or port not in (443, 80):
        raise ValueError("Unknown service")
    name = HOSTS[index - 2]
    if port == 80 and name not in ("ip-api.com", "ipinfo.io"):
        raise ValueError("Unexpected cleartext service")
    return f"{name}:{port}".encode("ascii")


async def _bridge(reader, writer, gate):
    # Each stream is a single CONNECT tunnel. The guest only sends a service
    # index. It never receives the local proxy password or subscription data.
    streams = {}
    tasks = set()
    lock = asyncio.Lock()
    reference = getattr(gate, "reference_ip", "")

    async def supply_echo(channel, queue):
        # The isolated guest reads its IPv4/IPv6 input from an HTTP root
        # request on the local ipinfo alias. Supply only the real, validated
        # echo from this node. No location, ASN, or risk data is synthesized.
        request = bytearray()
        while b"\r\n\r\n" not in request:
            request.extend(await asyncio.wait_for(queue.get(), timeout=5))
            if len(request) > 16384:
                return
        lines = bytes(request).split(b"\r\n")
        if lines[0] not in (b"GET / HTTP/1.1", b"GET / HTTP/1.0"):
            return
        if not any(line.lower() in (b"host: ipinfo.io", b"host: ipinfo.io:80") for line in lines):
            return
        body = json.dumps({"ip": reference}).encode("ascii")
        await send(
            b"D",
            channel,
            b"HTTP/1.1 200 OK\r\nConnection: close\r\nContent-Type: application/json\r\n"
            + b"Content-Length: "
            + str(len(body)).encode("ascii")
            + b"\r\n\r\n"
            + body,
        )
        gate.supplied_ip = reference

    async def send(kind, channel, body=b""):
        async with lock:
            writer.write(FRAME.pack(kind, channel, len(body)) + body)
            await writer.drain()

    async def relay(channel, target, queue):
        remote = None
        sending = None
        try:
            if reference:
                if target == b"ipinfo.io:80":
                    await supply_echo(channel, queue)
                    return
                # Do not let a different connection overwrite the first sample.
                # Database HTTPS streams remain end-to-end and are never rewritten.
                if target.partition(b":")[0].decode("ascii") in IDENTITY:
                    return
            upstream, remote = await asyncio.open_connection("127.0.0.1", gate.server_address[1])
            remote.write(
                b"CONNECT "
                + target
                + b" HTTP/1.1\r\nHost: "
                + target
                + b"\r\nProxy-Authorization: "
                + gate.auth
                + b"\r\n\r\n"
            )
            await remote.drain()
            head = await asyncio.wait_for(upstream.readuntil(b"\r\n\r\n"), 25)
            if head.split(b" ", 2)[1] != b"200":
                return

            async def upload():
                try:
                    while True:
                        remote.write(await queue.get())
                        await remote.drain()
                finally:
                    remote.close()

            sending = asyncio.create_task(upload())
            while data := await upstream.read(16384):
                await send(b"D", channel, data)
        except (OSError, EOFError, TimeoutError, asyncio.LimitOverrunError):
            pass
        finally:
            if sending:
                sending.cancel()
                await asyncio.gather(sending, return_exceptions=True)
            if remote:
                remote.close()
            if streams.pop(channel, None) is not None and not writer.is_closing():
                try:
                    await send(b"X", channel)
                except OSError:
                    pass

    last = 0
    try:
        while True:
            kind, ch, size = FRAME.unpack(await reader.readexactly(FRAME.size))
            if size > (98304 if kind == b"R" else 16384):
                raise ValueError("Guest frame exceeds limit")
            body = await reader.readexactly(size)
            if kind == b"R":
                return ch, body.decode("utf8", "replace")
            if kind == b"O":
                if ch <= last or len(streams) >= 96 or ch > 1024:
                    raise ValueError("Unexpected stream")
                last = ch
                try:
                    target = destination(body)
                except ValueError:
                    # Some providers use plain HTTP with credentials. Deny only
                    # this stream and keep the other independent checks alive.
                    await send(b"X", ch)
                    continue
                queue = asyncio.Queue(maxsize=64)
                task = asyncio.create_task(relay(ch, target, queue))
                streams[ch] = (task, queue)
                tasks.add(task)
                task.add_done_callback(tasks.discard)
            elif kind == b"D" and ch in streams:
                streams[ch][1].put_nowait(body)
            elif kind == b"X" and ch in streams:
                streams.pop(ch)[0].cancel()
            elif kind not in (b"X", b"D"):
                raise ValueError("Unexpected guest message")
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


async def _run(root, gate, family, stop, limit):
    nonce = secrets.token_hex(16)
    result = asyncio.get_running_loop().create_future()
    connected = False

    async def accept(reader, writer):
        nonlocal connected
        trusted = False
        try:
            expected = FRAME.pack(b"H", 0, len(nonce)) + nonce.encode("ascii")
            greeting = await asyncio.wait_for(reader.readexactly(len(expected)), 45)
            if connected or not secrets.compare_digest(greeting, expected):
                return
            trusted = connected = True
            status, data = await _bridge(reader, writer, gate)
            if not result.done():
                result.set_result((status, data))
        except Exception:
            if trusted and not result.done():
                result.set_exception(Problem("隔离通信中断，已丢弃本次结果。"))
        finally:
            writer.close()

    server = await asyncio.start_server(accept, "127.0.0.1", 0)
    async with server:
        port = server.sockets[0].getsockname()[1]
        process = subprocess.Popen(
            arguments(root, port, nonce, family),
            cwd=root / "emulator",
            env=child_environment(),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        close = None
        try:
            close = host.child_job(process)
            loop = asyncio.get_running_loop()
            until = loop.time() + limit
            while True:
                if stop.is_set():
                    raise Problem("已停止")
                done, _ = await asyncio.wait({result}, timeout=0.2)
                if done:
                    return result.result()
                if process.poll() is not None:
                    raise Problem("隔离环境退出，未取得有效的组件报告。")
                if loop.time() >= until:
                    raise Problem("逐节点风控超时")
        finally:
            if not result.done():
                result.cancel()
            if process.poll() is None:
                process.kill()
            process.wait()
            if close:
                close()


def execute_security(gate, family, stop, limit=135):
    if stop.is_set():
        raise Problem("已停止")
    return asyncio.run(_run(runtime(), gate, family, stop, limit))
