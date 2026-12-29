"""Validate untrusted UI/CLI choices before dispatch."""

from .catalog import DEFAULT, GLOBE, GROUPS, MODULES
from .models import Problem


def wants_platforms(opts):
    return bool(opts["groups"] or opts["sites"])


DEFAULT_WORKERS = 4
MAX_WORKERS = 8


def network_budget(opts, node_count):
    # Each node may have *two* active UnlockTests processes. Limit the number
    # of concurrent platform tasks across both dimensions, not the test list.
    workers = max(1, min(opts["workers"], node_count))
    platforms = min(6, 48 // (workers * len(opts["families"])))
    return workers, platforms


def options(raw):
    if not isinstance(raw, dict):
        raise Problem("未收到检测选项")

    def number(key, base, low, high):
        value = raw.get(key, base)
        if type(value) is not int or not low <= value <= high:
            raise Problem("检测参数超出范围")
        return value

    def items(key, base):
        a = raw.get(key, base)
        if not isinstance(a, list) or any(type(i) not in (int, str) for i in a):
            raise Problem("选项格式错误")
        return list(dict.fromkeys(a))

    r = {
        "families": items("families", [4, 6]),
        "sites": items("sites", DEFAULT),
        "groups": items("groups", []),
        "modules": items("modules", []),
        "interval": number("interval", 0, 0, 1440),
        "workers": number("workers", DEFAULT_WORKERS, 1, MAX_WORKERS),
        "samples": number("samples", 1, 1, 5),
        "retry": bool(raw.get("retry", True)),
        "recover": bool(raw.get("recover", True)),
        "echo": bool(raw.get("echo", True)),
        "nodeSecurity": raw.get("nodeSecurity", False),
        "nearby": bool(raw.get("nearby", True)),
        "location": raw.get("location", "GZ"),
        "routes": items("routes", []),
    }
    if type(r["nodeSecurity"]) is not bool:
        raise Problem("无效的逐节点风控选项")
    if r["nodeSecurity"]:
        r["echo"] = True
    if not r["families"] or set(r["families"]) - {4, 6}:
        raise Problem("请至少选择一种 IP 协议")
    if set(r["modules"]) - set(MODULES) or set(r["routes"]) - {"tracert", "pathping"}:
        raise Problem("诊断选项无效")
    if r["groups"]:
        r["sites"] = []
    if any(type(k) is not int or k not in GROUPS for k in r["groups"]):
        raise Problem("官方分组无效")
    if any(k not in GLOBE for k in r["sites"]):
        raise Problem("包含未知平台")
    if 0 < r["interval"] < 5:
        raise Problem("轮询间隔至少 5 分钟")
    if r["interval"] and (r["modules"] or r["routes"]):
        raise Problem("本机检测和线路检查只能运行一次，请将「频率」改为「单次」。")
    if not (wants_platforms(r) or r["echo"] or r["modules"] or r["routes"]):
        raise Problem("请至少选择一个检测项目")
    if r["location"] not in ["BJ", "SH", "CD", "GZ", "ALL"]:
        raise Problem("无效地区")
    return r
