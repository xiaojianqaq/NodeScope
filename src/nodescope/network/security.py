"""Per-node reports. A local diagnostic cannot populate this field."""

import re

from ..components.sanitize import clean
from ..components.security_hosts import DATABASES, IDENTITY
from ..components.security_vm import execute_security
from ..core.models import Problem
from .gateway import gateway, public_ip

NOTICE = "查询使用首次有效回显。按连接来源判定的服务可能看到其他出口。不含 DNS 黑名单。"


def unavailable(message):
    return {"status": "unavailable", "note": message, "report": "", "contacted": 0}


def interpret(family, code, raw, hosts, reference_ip=""):
    identified = public_ip(reference_ip, family) or set(hosts).intersection(IDENTITY)
    if code or not identified or not set(hosts).intersection(DATABASES):
        return unavailable("未观察到完整的出口与风控查询，已隔离结果。")
    lines = []
    for line in clean(raw, 64000).splitlines():
        if re.search(
            r"(?i)https?://|项目地址|DNS\s*[-－]?\s*黑名单|DNSBL|key\s*[:=]|bearer |token\s*[:=]",
            line,
        ):
            continue
        if re.search(r"(?i)127\.0\.2\.|fd31::", line):
            return unavailable("组件返回隔离环境的内部地址，已丢弃。")
        if line.strip() and not re.fullmatch(r"[-=─\s]+", line):
            lines.append(line.rstrip())
    report = "\n".join(lines)
    families = re.findall(r"(?im)^\s*ipv([46])\s*[:：]\s*$", report)
    if families != [str(family)] or not re.search(
        r"(?m)^\s*(?:是否|使用类型|公司类型|威胁级别|流量占比|[^\n:：]{1,12}得分)[^:：\n]*[:：][ \t]*\S+",
        report,
    ):
        return unavailable("未取得该协议的有效风控字段。")
    scores = {}
    for key, label in (
        ("fraud", "欺诈得分"),
        ("abuse", "滥用得分"),
        ("proxy", "是否代理"),
        ("usage", "使用类型"),
    ):
        match = re.search(
            r"(?m)^[ \t]*" + label + r"(?:[（(][^)\n）]*[）)])?[ \t]*[:：][ \t]*(.+)$", report
        )
        if match:
            scores[key] = match.group(1).strip()[:240]
    return {
        "status": "observed",
        "note": NOTICE,
        "report": report,
        "contacted": len(set(hosts)),
        "fields": scores,
        "referenceIP": reference_ip,
    }


def security_probe(proxy, family, stop, limiter=None, *, reference_ip=""):
    target = public_ip(reference_ip, family)
    if not target:
        return unavailable("没有该协议的有效公网 IP。")
    if limiter:
        while not stop.is_set():
            if limiter.acquire(timeout=0.2):
                break
        else:
            return unavailable("已停止")
    try:
        if stop.is_set():
            return unavailable("已停止")
        # The local VM link is always IPv4. The gateway enforces the external
        # destination family with per-node DNS, including for IPv6 lookups.
        with gateway(proxy, family, stop, strict=True, bind6=False) as gate:
            gate.reference_ip = target
            gate.supplied_ip = ""
            code, raw = execute_security(gate, family, stop)
            if gate.supplied_ip != target:
                return unavailable("组件没有读取本次回显地址，无法确认查询目标。")
            seen = set(gate.hosts)
        return interpret(family, code, raw, seen, target)
    except Problem as exc:
        return unavailable(str(exc))
    except Exception:
        return unavailable("隔离检测未完成，未切换到本机检测。")
    finally:
        if limiter:
            limiter.release()


def reconcile(result):
    sec = result.get("security")
    if not sec or sec["status"] != "observed":
        return
    samples = result["samples"]
    if not samples or sec.get("referenceIP") != samples[0]:
        result["security"] = unavailable("查询目标与首次回显不符，未采用这份报告。")
        return
    if any(ip != samples[0] for ip in samples[1:]):
        sec.update(basis="first", note="检测期间出口发生变化。" + NOTICE)
    elif len(samples) == 1:
        sec.update(basis="single", note="仅取得一次有效回显。" + NOTICE)
    else:
        sec.update(basis="consistent", note=NOTICE)
