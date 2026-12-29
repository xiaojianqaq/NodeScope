"""GUI-independent scan lifecycle and timer."""

from __future__ import annotations

import threading
import time
from copy import deepcopy
from datetime import datetime, timedelta
from pathlib import Path

from .. import __version__
from .catalog import ENGINE, MODULES
from .models import Problem, now, row
from .options import DEFAULT_WORKERS, MAX_WORKERS, network_budget, options
from .ports import Services
from .scheduler import scan

BUSY = {"preparing", "running", "stopping", "waiting", "saving"}


class ScanController:
    """Own one active scan. External operations enter through Services."""

    def __init__(self, services: Services, folder: Path, preference: Path | None = None):
        self._services = services
        self._folder = folder
        self._preference = preference
        self._workers = DEFAULT_WORKERS
        if preference:
            try:
                value = int(preference.read_text(encoding="ascii"))
                if 1 <= value <= MAX_WORKERS:
                    self._workers = value
            except (ValueError, OSError):
                pass
        self._started_at = None
        self._elapsed = None
        self._lock = threading.RLock()
        self._stop = threading.Event()
        self._profile = None
        self._thread = None
        self._rows = {}
        self._phase = "idle"
        self._v = 0
        self._message = ""
        self._error = ""
        self._count = self._total = self._round = 0
        self._local = {}
        self._when = ""
        self._options = {}
        self._ids = []
        self._scope = ""
        self._previous = {}

    @property
    def report_folder(self) -> Path:
        return self._folder

    def wait(self, timeout=None):
        """Join a background round without holding the callback lock."""
        with self._lock:
            thread = self._thread
        if thread is not None:
            thread.join(timeout)
        return self.state()

    def snapshot(self):
        with self._lock:
            return deepcopy(self._current_round())

    def _set(self, phase):
        if self._started_at is not None and phase in {"saving", "error", "stopped", "done"}:
            self._elapsed = round(time.monotonic() - self._started_at, 2)
            self._started_at = None
        self._v += 1
        self._phase = phase

    def _load(self):
        self._count = self._total = 0
        self._local = {}
        self._message = self._when = ""
        try:
            p = self._services.load_profile()
        except Problem as e:
            self._error = str(e)
        except Exception:
            self._error = "Clash Verge 配置无法读取。"
        else:
            self._profile = p
            self._rows = {n.id: row(n) for n in p.nodes}
            self._error = ""
            self._set("idle")
            return True
        self._profile = None
        self._rows = {}
        self._set("error")
        return False

    def refresh(self):
        with self._lock:
            if self._phase not in BUSY:
                self._round = 0
                self._scope = ""
                self._options = {}
                self._ids = []
                self._elapsed = None
                self._load()
            return self.state()

    def state(self, version=-1):
        with self._lock:
            if version == self._v:
                return None
            p = self._profile
            elapsed = (
                self._elapsed
                if self._started_at is None
                else round(time.monotonic() - self._started_at, 2)
            )
            return {
                "version": self._v,
                "phase": self._phase,
                "rows": list(self._rows.values()),
                "count": self._count,
                "total": self._total,
                "round": self._round,
                "suggestedWorkers": self._workers,
                "elapsed": elapsed,
                "when": self._when,
                "error": self._error,
                "message": self._message,
                "tun": p.tun if p else False,
                "skipped": p.skipped if p else 0,
                "notices": list(p.notices) if p else [],
                "local": dict(self._local),
                "options": self._options,
                "scope": self._scope,
                "engine": ENGINE,
                "app_version": __version__,
                "saved": self._folder.is_dir(),
            }

    def _remember(self):
        self._previous = {
            (r["name"], r["protocol"]): {f: s["samples"] for f, s in r["stacks"].items()}
            for r in self._rows.values()
            if r["state"] == "done"
        }

    def _prepare(self, nodes):
        self._started_at = time.monotonic()
        self._elapsed = None
        self._options["platformWorkers"] = network_budget(self._options, len(nodes))[1]
        self._round += 1
        self._ids = [n.id if n else 0 for n in nodes]
        if self._scope != "live":
            self._rows.pop(0, None)
        for n in nodes:
            self._rows[n.id if n else 0] = dict(row(n), state="queued")
        self._count = 0
        self._total = len(nodes)
        self._when = now()
        self._local = {}
        self._error = self._message = ""
        if self._dependencies():
            self._message = "正在准备检测组件…"
            self._set("preparing")
        else:
            self._set("running")

    def _dependencies(self):
        opts = self._options
        names = ["UnlockTests"] if opts["sites"] or opts["groups"] else []
        names.extend(opts["modules"])
        if opts["nodeSecurity"]:
            names.append("security-vm")
        return names

    def _ready(self):
        # Run once per round, after selection validation and before any node is
        # dispatched. Do not hold the status lock during disk or network I/O.
        for name in self._dependencies():
            with self._lock:
                if self._stop.is_set():
                    return False
                label = {"security-vm": "节点 IP 纯净度", "UnlockTests": "网站解锁"}.get(
                    name, MODULES.get(name, name)
                )
                self._message = f"正在准备并校验 {label}…"
                self._v += 1
            if name == "security-vm":
                self._services.ensure_security()
            else:
                self._services.ensure_component(name)
        with self._lock:
            if self._stop.is_set():
                return False
            self._message = ""
            if self._phase == "preparing":
                self._set("running")
        return True

    def start(self, scope, ids, raw):
        with self._lock:
            if self._phase in BUSY:
                return "请等待上一轮结束。"
            if scope not in ("all", "selected", "live", "local"):
                return "检测范围无效。"
            try:
                opts = options(raw)
                if scope == "local":
                    opts["nodeSecurity"] = False
                elif opts["nodeSecurity"]:
                    if scope == "live":
                        return "逐节点检查 IP 纯净度，请点「检测所选」或「检测全部」。"
                    if self._services.ensure_security is None:
                        return "此版本不支持检测节点 IP 纯净度。"
                if scope == "selected" and (
                    not isinstance(ids, list) or any(type(i) is not int or i < 1 for i in ids)
                ):
                    return "节点选择无效。"
                if scope == "local":
                    if not opts["modules"]:
                        return "请先选择要在本机检测的内容。"
                    opts["sites"], opts["groups"], opts["echo"] = [], [], False
                if not (opts["sites"] or opts["groups"] or opts["echo"] or opts["routes"]):
                    scope = "local"
                if opts["routes"] and (scope != "selected" or len(ids) != 1):
                    return "检查沿途线路时，请只勾选一个节点，再点「检测所选」。"
                if scope != "all" and opts["interval"]:
                    return "定时轮询仅用于全部订阅节点。"
                self._remember()
                if scope in ("all", "live") or (not self._profile and scope != "local"):
                    if not self._load():
                        return self._error
                if scope == "local":
                    nodes = []
                elif scope == "live":
                    nodes = [None]
                else:
                    nodes = [n for n in self._profile.nodes if scope == "all" or n.id in ids]
                    if scope == "selected" and len(nodes) != len(set(ids)):
                        return "所选节点已变化，请重新读取订阅。"
                    if not nodes:
                        return "请先勾选节点。"
            except Problem as exc:
                return str(exc)
            except Exception:
                return "配置不完整。"
            if scope in ("all", "selected") and self._workers != opts["workers"]:
                self._workers = opts["workers"]
                if self._preference:
                    try:
                        self._preference.parent.mkdir(parents=True, exist_ok=True)
                        self._preference.write_text(str(self._workers), encoding="ascii")
                    except OSError:
                        pass
            self._options = opts
            self._round = 0
            self._scope = scope
            self._stop.clear()
            self._prepare(nodes)
            self._thread = threading.Thread(target=self._worker, args=(nodes,), daemon=False)
            self._thread.start()
            return ""

    def _update(self, r):
        with self._lock:
            if r["state"] == "done":
                self._count += 1
                r["previous"] = self._previous.get((r["name"], r["protocol"]), {})
            self._rows[r["id"]] = r
            self._v += 1

    def _put(self, name, body):
        with self._lock:
            self._local[name] = body
            self._v += 1

    def _current_round(self):
        data = self.state()
        data["rows"] = [n for n in data["rows"] if n["id"] in self._ids]
        return data

    def _worker(self, nodes):
        try:
            while True:
                if not self._ready():
                    with self._lock:
                        for idx in self._ids:
                            self._rows[idx] = dict(self._rows[idx], state="stopped")
                        self._message = "已停止"
                        self._set("stopped")
                    return
                scan(
                    self._services,
                    self._profile,
                    nodes,
                    self._options,
                    self._stop,
                    self._update,
                    self._put,
                )
                with self._lock:
                    self._when = now()
                    for idx in self._ids:
                        if self._rows[idx]["state"] in ("queued", "busy"):
                            self._rows[idx] = dict(self._rows[idx], state="stopped")
                    self._set("saving")
                    completed = "stopped" if self._stop.is_set() else "done"
                    data = dict(self._current_round(), phase=completed, saved=True)
                if self._count or self._local:
                    self._services.save_reports(self._folder, data)
                with self._lock:
                    gap = self._options["interval"]
                    self._message = (
                        "报告已保存 · HTML / CSV / TXT / JSON"
                        if self._count or self._local
                        else "已停止"
                    )
                    if not gap or self._stop.is_set():
                        self._set("stopped" if self._stop.is_set() else completed)
                        return
                    self._message = "下一轮 " + (datetime.now() + timedelta(minutes=gap)).strftime(
                        "%H:%M"
                    )
                    self._set("waiting")
                if self._stop.wait(gap * 60):
                    with self._lock:
                        self._message = "定时轮询已停止"
                        self._set("stopped")
                    return
                with self._lock:
                    self._remember()
                    if not self._load():
                        return
                    nodes = self._profile.nodes
                    self._prepare(nodes)
        except Exception as exc:
            with self._lock:
                if self._phase in ("preparing", "stopping"):
                    for idx in self._ids:
                        if self._rows[idx]["state"] == "queued":
                            self._rows[idx] = dict(self._rows[idx], state="stopped")
                    self._message = ""
                    if self._stop.is_set():
                        self._message = "已停止"
                        self._set("stopped")
                        return
                self._error = (
                    str(exc)
                    if isinstance(exc, Problem)
                    else "报告写入失败，请检查文件夹权限。"
                    if self._phase == "saving"
                    else "执行异常，已停止。"
                )
                self._set("error")

    def stop(self):
        with self._lock:
            if self._phase in BUSY:
                self._stop.set()
                self._set("stopping")
