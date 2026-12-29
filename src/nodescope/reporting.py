"""Public scan snapshots to offline HTML, UTF-8 CSV/TXT and JSON."""

import csv
import io
import json
import sys
from datetime import datetime
from importlib.resources import files

from . import __version__, assets
from .components import bundle
from .components.security_vm import available as security_available
from .components.security_vm import embedded as security_embedded
from .core.catalog import DEFAULT, GLOBE, GROUPS, LABEL, MODULES
from .core.options import DEFAULT_WORKERS, MAX_WORKERS

ASSETS = files(assets)
BASIS = {"consistent": "多次回显一致", "first": "出口变化，取首个 IP", "single": "单次回显"}


def page(snapshot=None, *, browser=False):
    browser = bool(browser and snapshot is None)
    data = {
        "browser": browser,
        "offlineTools": snapshot is None and bundle.included(),
        "embeddedVM": snapshot is None and security_embedded(),
        "hasSecurity": (
            bool(snapshot.get("options", {}).get("nodeSecurity"))
            if snapshot
            else security_available()
        ),
        "unix": sys.platform in ("linux", "darwin"),
        "globe": GLOBE,
        "labels": LABEL,
        "defaults": DEFAULT,
        "maxWorkers": MAX_WORKERS,
        "defaultWorkers": DEFAULT_WORKERS,
        "modules": MODULES,
        "groups": GROUPS,
        "snapshot": snapshot,
    }
    raw = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    return (
        (ASSETS / "region.html")
        .read_text("utf8")
        .replace("connect-src 'none'", "connect-src 'self'" if browser else "connect-src 'none'")
        .replace("/*VERSION*/", __version__)
        .replace("/*STYLE*/", (ASSETS / "region.css").read_text("utf8"))
        .replace("/*APP*/", (ASSETS / "region.js").read_text("utf8"))
        .replace("/*MODEL*/", raw)
    )


def excel(value):
    if isinstance(value, str) and value.lstrip().startswith(
        ("=", "-", "+", "@", "＝", "＋", "－", "＠")
    ):
        return "'" + value
    return value


def report(snapshot, fmt):
    if fmt == "html":
        return page(snapshot).encode("utf8")
    if fmt == "json":
        return json.dumps(snapshot, ensure_ascii=False, indent=2).encode("utf8")
    txt = [
        f"NodeScope · Region  |  {__version__}",
        snapshot["when"],
        "Region 和 CDN 分列。当前分流依据实际规则，IP 回显不代表所有平台均使用该 IP。",
    ]
    stream = io.StringIO(newline="")
    writer = csv.writer(stream)
    security = any(
        "security" in s for n in snapshot["rows"] for s in n["stacks"].values()
    ) or snapshot.get("options", {}).get("nodeSecurity")
    security_columns = (
        [
            "逐节点风控",
            "风控说明",
            "已连接域名",
            "欺诈得分",
            "滥用得分",
            "是否代理",
            "使用类型",
            "原版风控报告",
            "查询 IP",
            "回显依据",
        ]
        if security
        else []
    )
    writer.writerow(
        [
            "序号",
            "节点",
            "协议",
            "时间",
            "地址族/模式",
            "前置出口",
            "后置出口",
            "全部采样",
            "校验",
            "平台",
            "状态",
            "Region",
            "CDN",
            "解锁类型",
            "详情",
            "错误",
            "链路提示",
            "重试前状态",
            "节点用时(秒)",
            "本轮节点并发上限",
            "出口补测",
        ]
        + security_columns
    )
    for n in snapshot["rows"]:
        txt += ["", f"#{n['id']}  {n['name']}   {n['protocol']}   {n['time']}  {n['error']}"]
        addresses = [
            f"v{f} {stack['samples'][0]}"
            for f, stack in n["stacks"].items()
            if stack.get("samples")
        ]
        if addresses:
            txt.append("首次有效回显　" + "　|　".join(addresses))
        for f, s in (n["stacks"] or {"": {}}).items():
            family = ("IPv" + f if s.get("strict") else "按规则分流 / 请求模式 " + f) if f else ""
            ips = s.get("samples", [])
            txt += [
                "",
                family
                + "    "
                + s.get("binding", "")
                + "    "
                + ", ".join(ips)
                + "    "
                + s.get("error", ""),
            ]
            sec = s.get("security") or {}
            fields = sec.get("fields", {})
            basis = BASIS.get(sec.get("basis"), "")
            if sec:
                txt.append("逐节点风控 · securityCheck · " + sec["status"])
                if sec.get("referenceIP"):
                    txt.append(f"查询 IP　{sec['referenceIP']}　{basis}")
                txt += [sec["note"], sec["report"]]
            for idx, x in enumerate(s.get("checks") or [{}]):
                region = x.get("region", "")
                cdn = x.get("kind") == "CDN"
                record = [
                    n["id"],
                    n["name"],
                    n["protocol"],
                    n["time"],
                    family,
                    s.get("before", {}).get("ip"),
                    s.get("after", {}).get("ip"),
                    " / ".join(ips),
                    s.get("binding"),
                    x.get("name"),
                    x.get("status"),
                    "" if cdn else region,
                    region if cdn else "",
                    x.get("unlock_type"),
                    x.get("info"),
                    x.get("error"),
                    s.get("error") or n.get("error") or n["state"],
                    x.get("first_status"),
                ]
                record.extend(
                    [
                        n.get("seconds"),
                        snapshot.get("options", {}).get("workers"),
                        "是" if n.get("rechecked") else "否",
                    ]
                )
                if security:
                    record.extend(
                        [
                            sec.get("status"),
                            sec.get("note"),
                            sec.get("contacted"),
                            fields.get("fraud"),
                            fields.get("abuse"),
                            fields.get("proxy"),
                            fields.get("usage"),
                            sec.get("report") if idx == 0 else "",
                            sec.get("referenceIP"),
                            basis,
                        ]
                    )
                writer.writerow(list(map(excel, record)))
                if x:
                    txt.append(
                        "  ".join(
                            p
                            for p in (
                                x["name"],
                                x["status"],
                                "首次超时后重试" if x.get("first_status") else "",
                                f"({x['kind']} {region})" if region else "",
                                x.get("unlock_type"),
                                x.get("info"),
                                x.get("error"),
                            )
                            if p
                        )
                    )
        for key, body in n["routes"].items():
            txt += ["", "本机 → 节点入口  " + key, body]
    for key, body in snapshot["local"].items():
        txt += ["", "本机诊断 · 不归入订阅节点  " + MODULES[key], body]
    if fmt == "txt":
        return "\r\n".join(txt).encode("utf-8-sig")
    if fmt == "csv":
        return stream.getvalue().encode("utf-8-sig")
    raise ValueError("format")


def save_reports(folder, data):
    # Render all formats before creating files so malformed data leaves no partial report.
    payloads = {fmt: report(data, fmt) for fmt in ("csv", "html", "txt", "json")}
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    stem = f"平台地区-{stamp}-第{data['round']}轮"
    for fmt, body in payloads.items():
        with (folder / (stem + "." + fmt)).open("xb") as out:
            out.write(body)
    return stem
