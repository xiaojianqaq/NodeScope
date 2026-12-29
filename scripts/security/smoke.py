"""Offline concurrency check for a prepared runtime. Never forwards to the internet."""

import argparse
import json
import os
import secrets
import socketserver
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from nodescope.components.security_vm import execute_security
from nodescope.network.gateway import Local, basic, header


class Fixture(socketserver.BaseRequestHandler):
    def handle(self):
        self.request.settimeout(5)
        data, _ = header(self.request)
        if self.server.auth not in data:
            self.server.mismatch.set()
            return
        if data.split(b" ", 2)[1] != b"ipinfo.io:80":
            self.request.sendall(b"HTTP/1.1 502 Bad Gateway\r\nContent-Length: 0\r\n\r\n")
            return
        self.request.sendall(b"HTTP/1.1 200 Connection Established\r\n\r\n")
        header(self.request)
        self.server.sync.wait(timeout=35)
        self.server.received.set()
        payload = json.dumps(
            {
                "ip": f"203.0.113.{self.server.tag}",
                "city": "Example",
                "region": "Sample",
                "country": "US",
                "org": f"AS6450{self.server.tag} Example",
                "asn": f"AS6450{self.server.tag}",
            }
        ).encode()
        self.request.sendall(
            b"HTTP/1.1 200 OK\r\nConnection: close\r\nContent-Type: application/json\r\n"
            + b"Content-Length: "
            + str(len(payload)).encode()
            + b"\r\n\r\n"
            + payload
        )


def check(tag, barrier):
    with Local(("127.0.0.1", 0), Fixture) as gate:
        gate.received = threading.Event()
        gate.mismatch = threading.Event()
        gate.tag, gate.sync = tag, barrier
        gate.auth = basic(secrets.token_hex(16))
        thread = threading.Thread(target=gate.serve_forever, args=(0.08,), daemon=True)
        thread.start()
        try:
            rc, text = execute_security(gate, 4, threading.Event(), limit=95)
            if (
                rc
                or gate.mismatch.is_set()
                or not gate.received.is_set()
                or f"6450{tag}" not in text
                or f"6450{3 - tag}" in text
            ):
                raise RuntimeError("The simulated exit did not match its assigned guest")
        finally:
            gate.shutdown()
            thread.join(1)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runtime", type=Path)
    args = parser.parse_args()
    os.environ["NODESCOPE_SECURITY_VM"] = str(args.runtime.resolve())
    sync = threading.Barrier(2)
    with ThreadPoolExecutor(2) as pool:
        tasks = [pool.submit(check, tag, sync) for tag in (1, 2)]
        for task in tasks:
            task.result()
    print("PASS: two concurrent original components, two different simulated exits")


if __name__ == "__main__":
    main()
