"""Translate only official UnlockTests output. Never infer a missing Region."""

import json

from ..core.catalog import GLOBE, GROUPS, LABEL
from ..core.models import Problem
from ..platforms.process import execute
from .registry import component
from .sanitize import clean


def parse_ut(data, family):
    try:
        obj = json.loads(data.lstrip("\ufeff \n\r"))
        if (
            isinstance(obj, dict)
            and obj.get("schema_version", "goecs.unlocktests/v1") != "goecs.unlocktests/v1"
        ):
            raise ValueError()
        rows = obj["results"] if isinstance(obj, dict) else obj
        if not isinstance(rows, list) or not rows:
            raise ValueError()
        out = []
        for item in rows:
            if item.get("ip_version", "").lower() != f"ipv{family}":
                raise Problem("组件返回了其他协议的结果，已隔离。")
            record = {
                k: clean(item.get(k))
                for k in ("name", "status", "region", "info", "unlock_type", "error", "ip_version")
            }
            if not record["name"] or not record["status"]:
                raise ValueError()
            record["kind"] = "CDN" if "cdn" in record["name"].lower() else "Region"
            out.append(record)
        return out
    except (ValueError, TypeError, AttributeError, KeyError):
        raise Problem("组件未返回有效的平台数据。") from None


def selection(opts, family):
    groups = opts.get("groups", [])
    if groups:
        if not all(type(k) is int and k in GROUPS for k in groups):
            raise Problem("官方分组无效")
        return ["-region", ",".join(map(str, groups))]
    chosen = opts.get("sites", [])
    if not all(s in GLOBE for s in chosen):
        raise Problem("包含未知平台")
    if set(chosen) == set(GLOBE):
        return ["-f", "0"]
    return ["-test", ",".join(dict.fromkeys(chosen))] if chosen else []


def run_ut(opts, family, gate, stop):
    chosen = selection(opts, family)
    if not chosen:
        return []
    limit = 220 if opts.get("groups") else 135
    args = [
        *chosen,
        "-json",
        "-m",
        str(family),
        "-http-proxy",
        gate.url,
        "-conc",
        str(opts.get("platformWorkers", 6)),
        "-timeout",
        str(limit) + "s",
    ]
    rc, data, err = execute(component("UnlockTests"), args, stop, limit + 10)
    if not data.strip() and rc:
        raise Problem("官方组件执行失败，未取得平台结果。")
    records = parse_ut(data, family)
    if not gate.hosts:
        raise Problem("未观察到平台代理连接，拒绝将结果归入此节点。")
    # The first HTTPS request may pay for the DNS and node handshakes. Retry only
    # timeouts for known, selected providers. Do not repeat explicit denials.
    if opts.get("retry", True) and not opts.get("groups") and not stop.is_set():
        aliases = {LABEL.get(x, x): x for x in opts.get("sites", [])}
        expired = {
            r["name"]: r for r in records if r["status"] == "Timeout" and r["name"] in aliases
        }
        if expired:
            retry = [
                "-test",
                ",".join(aliases[n] for n in expired),
                "-json",
                "-m",
                str(family),
                "-http-proxy",
                gate.url,
                "-conc",
                str(min(3, opts.get("platformWorkers", 3))),
                "-timeout",
                "85s",
            ]
            try:
                _, data, _ = execute(component("UnlockTests"), retry, stop, 93)
                for result in parse_ut(data, family):
                    if result["name"] in expired:
                        result["first_status"] = "Timeout"
                        expired[result["name"]].update(result)
            except (Problem, OSError):
                pass
    return records
