"""Local UI for systems without a WebView. No subscription data is served by GET."""

from __future__ import annotations

import json
import secrets
import sys
import threading
import time
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from ..core.controller import BUSY, ScanController
from ..core.models import Problem
from ..reporting import page, report
from .bridge import Bridge

MAX_POST = 256 * 1024


class LocalUI(ThreadingHTTPServer):
    allow_reuse_address = False
    daemon_threads = True

    def __init__(self, controller: ScanController):
        self.controller = controller
        self.bridge = Bridge(controller)
        self.token = secrets.token_urlsafe(32)
        self.html = page(browser=True).encode("utf-8")
        self.closing = threading.Event()
        self.last_seen = time.monotonic()
        self.installing = threading.Lock()
        super().__init__(("127.0.0.1", 0), Request)
        self.host = f"127.0.0.1:{self.server_port}"
        self.origin = f"http://{self.host}"
        self.timeout = 0.5

    @property
    def url(self):
        # The fragment is not part of an HTTP request and is removed by the UI.
        return self.origin + "/#" + self.token

    def handle_error(self, request, client_address):
        # Do not send tracebacks or log request bodies, local paths or tokens.
        return

    def dispatch(self, name, args):
        if name == "state" and len(args) == 1 and type(args[0]) is int:
            return self.bridge.state(*args)
        if name == "refresh" and not args:
            return self.bridge.refresh()
        if (
            name == "start"
            and len(args) == 3
            and isinstance(args[0], str)
            and isinstance(args[1], list)
            and isinstance(args[2], dict)
        ):
            return self.bridge.start(*args)
        if name == "stop" and not args:
            return self.bridge.stop()
        if name == "reports" and not args:
            return self.bridge.reports()
        if name == "install_selected" and len(args) == 1:
            if not self.installing.acquire(blocking=False):
                return "正在安装组件，请稍候。"
            try:
                return self.bridge.install_selected(*args)
            finally:
                self.installing.release()
        if name == "quit" and not args:
            self.bridge.stop()
            self.closing.set()
            return ""
        raise ValueError("invalid operation")

    def serve_session(self):
        while not self.closing.is_set():
            self.handle_request()
            if time.monotonic() - self.last_seen > 180 and not self.installing.locked():
                if self.controller.state()["phase"] not in BUSY:
                    break
                self.last_seen = time.monotonic()


class Request(BaseHTTPRequestHandler):
    server: LocalUI
    timeout = 8

    def log_message(self, *args):
        pass

    def _reply(self, status, body=b"", mime="text/plain; charset=utf-8"):
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header(
            "Content-Security-Policy", "frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
        )
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.headers.get("Host") != self.server.host or self.path != "/":
            return self._reply(HTTPStatus.NOT_FOUND)
        self._reply(HTTPStatus.OK, self.server.html, "text/html; charset=utf-8")

    def _forbidden(self):
        self._reply(HTTPStatus.FORBIDDEN)
        # On Windows, closing a socket with unread request data can reset
        # the connection before the client receives the 403. Discard only a
        # bounded body after replying, without decoding or dispatching it.
        if self.headers.get("Transfer-Encoding"):
            return
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if 0 < size <= MAX_POST:
                self.connection.settimeout(0.25)
                self.rfile.read(size)
        except (OSError, ValueError):
            pass

    def do_POST(self):
        token = self.headers.get("X-NodeScope-Token", "")
        if (
            self.headers.get("Host") != self.server.host
            or self.headers.get("Origin") != self.server.origin
            or not token.isascii()
            or not secrets.compare_digest(token, self.server.token)
            or self.headers.get_content_type() != "application/json"
            or self.headers.get("Transfer-Encoding")
            or not self.path.startswith("/api/")
        ):
            return self._forbidden()
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= MAX_POST:
                raise ValueError()
            args = json.loads(self.rfile.read(size))
            if not isinstance(args, list):
                raise ValueError()
            method = self.path[5:]
            self.server.last_seen = time.monotonic()
            if method == "export" and len(args) == 1 and args[0] in ("html", "txt", "json", "csv"):
                snapshot = self.server.controller.snapshot()
                if not snapshot["rows"] and not snapshot["local"]:
                    return self._reply(HTTPStatus.NO_CONTENT)
                body = report(snapshot, args[0])
                mime = "application/octet-stream"
            else:
                result = self.server.dispatch(method, args)
                body = json.dumps(result, ensure_ascii=False).encode("utf8")
                mime = "application/json; charset=utf-8"
        except (ValueError, TypeError, RecursionError, KeyError, Problem):
            return self._reply(HTTPStatus.BAD_REQUEST)
        except Exception:
            return self._reply(HTTPStatus.INTERNAL_SERVER_ERROR)
        self._reply(HTTPStatus.OK, body, mime)


def run(controller):
    try:
        server = LocalUI(controller)
    except OSError:
        raise Problem("无法在本机回环地址启动界面。") from None
    with server:
        if sys.stdout and sys.stdout.isatty():
            print("仅限本机使用，请勿分享此链接。按 Ctrl+C 退出。", flush=True)
            print(server.url, flush=True)
        try:
            webbrowser.open(server.url, new=2)
        except (OSError, webbrowser.Error):
            pass
        try:
            server.serve_session()
        except KeyboardInterrupt:
            pass
        finally:
            controller.stop()
            controller.wait()
    return 0
