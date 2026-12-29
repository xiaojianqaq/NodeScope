"""Runs only in the disposable Linux guest. No network interface except lo."""

import os
import select
import socket
import struct
import sys

HEADER = struct.Struct("!cII")
# One independent guest per (node, IP family). Loopback aliases identify
# destinations and the host supplies a fixed allowlist. TLS remains end to end.
wire = os.open("/dev/vport0p1", os.O_RDWR)
channels = {}
listeners = []
serial = 0


def frame(kind, channel, payload=b""):
    data = memoryview(HEADER.pack(kind, channel, len(payload)) + payload)
    while data:
        count = os.write(wire, data)
        if not count:
            raise EOFError
        data = data[count:]


def receive(size):
    raw = bytearray()
    while len(raw) < size:
        part = os.read(wire, size - len(raw))
        if not part:
            raise EOFError
        raw.extend(part)
    return raw


def close(channel):
    stream = channels.pop(channel, None)
    if stream:
        stream.close()
        frame(b"X", channel)


def run():
    global serial
    if sorted(os.listdir("/sys/class/net")) != ["lo"]:
        raise RuntimeError("Unexpected network device")
    args = dict(arg.split("=", 1) for arg in open("/proc/cmdline").read().split() if "=" in arg)
    family = args["probe.family"]
    if family not in ("4", "6"):
        raise RuntimeError("Unexpected address family")
    for proto, host in ((socket.AF_INET, "0.0.0.0"), (socket.AF_INET6, "::")):
        for port in (80, 443):
            server = socket.socket(proto)
            if proto == socket.AF_INET6:
                server.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 1)
            server.bind((host, port))
            server.listen(128)
            listeners.append(server)
    frame(b"H", 0, args["probe.id"].encode("ascii"))
    read, write = os.pipe()
    pid = os.fork()
    if pid == 0:
        os.dup2(write, 1)
        os.dup2(os.open("/dev/null", os.O_RDWR), 2)
        os.execve(
            "/check",
            ["securityCheck", "-c", "ipv" + family, "-e", "yes", "-l", "zh"],
            {"HOME": "/tmp", "PATH": "/bin", "GODEBUG": "netdns=go", "LANG": "C.UTF-8"},
        )
    os.close(write)
    output = bytearray()
    while True:
        active = {s: i for i, s in channels.items()}
        ready, _, _ = select.select([read, wire, *listeners, *active], [], [], 10)
        for src in ready:
            if src == read:
                data = os.read(read, 8192)
                if data:
                    if len(output) < 98304:
                        output.extend(data)
                else:
                    status = os.waitpid(pid, 0)[1]
                    frame(b"R", 0 if status == 0 else 1, output[:98304])
                    return
            elif src == wire:
                kind, channel, size = HEADER.unpack(receive(HEADER.size))
                if size > 32768:
                    raise ValueError("Frame too large")
                body = receive(size)
                if kind == b"D" and channel in channels:
                    try:
                        channels[channel].sendall(body)
                    except OSError:
                        close(channel)
                else:
                    close(channel)
            elif src in listeners:
                stream, _ = src.accept()
                stream.settimeout(5)
                addr, port = stream.getsockname()[:2]
                index = socket.inet_pton(src.family, addr)[-1]
                serial += 1
                channels[serial] = stream
                frame(b"O", serial, struct.pack("!BH", index, port))
            elif active[src] in channels:
                channel = active[src]
                try:
                    data = src.recv(16384)
                except OSError:
                    data = b""
                if data:
                    frame(b"D", channel, data)
                else:
                    close(channel)


if __name__ == "__main__":
    try:
        run()
    except Exception as exc:
        print("Guest error", type(exc).__name__, file=sys.stderr, flush=True)
        raise
