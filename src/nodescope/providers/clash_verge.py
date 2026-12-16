"""Resolve the current subscription and its local providers without changing Clash."""

import os
import re
from pathlib import Path

import yaml

from ..core.models import Node, Problem, Profile
from ..platforms import host


def read_yaml(path):
    # Never include a PyYAML exception in a report. It may contain credentials.
    if path.stat().st_size > 64 * 1024 * 1024:
        raise Problem("配置文件超过 64 MB，无法安全读取。")
    data = yaml.load(path.read_bytes(), Loader=getattr(yaml, "CSafeLoader", yaml.SafeLoader))
    return data if isinstance(data, dict) else {}


def inside(root, path):
    if not path or not isinstance(path, str) or path.startswith(("\\\\", "//")):
        return None
    target = (root / path).resolve()
    if target.is_relative_to(root.resolve()) and target.is_file():
        return target
    return None


def installation(folder=None, binary=None):
    locations, dirs, names = host.discovery()
    where = folder or os.environ.get("NODESCOPE_VERGE_HOME") or os.environ.get("NODECHECK_HOME")
    if where:
        locations = [Path(where)]
    root = next((f.resolve() for f in locations if (f / "clash-verge.yaml").exists()), None)
    if not root:
        raise Problem("找不到 Clash Verge 运行配置。请打开 Clash Verge、选择订阅，然后重新读取。")
    try:
        preferred = read_yaml(root / "verge.yaml").get("clash_core")
    except (OSError, ValueError, yaml.YAMLError):
        preferred = None
    if preferred == "verge-mihomo-alpha" and len(names) >= 2:
        names[0], names[1] = names[1], names[0]
    choices = [x / name for name in names for d in dirs for x in (d, d / "resources")]
    override = binary or os.environ.get("NODESCOPE_CORE") or os.environ.get("NODECHECK_CORE")
    if override:
        choices = [Path(override)]
    core = next((x.resolve() for x in choices if x.is_file() and os.access(x, os.X_OK)), None)
    if not core:
        raise Problem("未找到可执行的 Mihomo 内核。请用 NODESCOPE_CORE 指定内核的完整路径。")
    return root, core


META = re.compile(
    r"^(?:剩[余餘].{0,8}(?:流量|时间|天数|重置)|流量(?:剩余|重置|使用)|"
    r"(?:距[离離])?(?:下次|下回).{0,6}重置|(?:套餐|订阅|账户|账号|会员)?(?:到期|过期)(?:[时间日期日]|[:：\s\d])|"
    r"(?:官网|网站|订阅地址|最新域名)[:：\s]|(?:traffic (?:left|remaining)|remaining traffic|"
    r"expires?(?: on| at)?|expiry|reset in)\s*[:：\d])",
    re.I,
)
BUILTINS = {
    "direct",
    "reject",
    "reject-drop",
    "pass",
    "pass-rule",
    "dns",
    "compatible",
    "select",
    "url-test",
    "load-balance",
    "fallback",
    "relay",
}


def is_notice(name):
    stripped = re.sub(r"^[^a-zA-Z0-9\u4e00-\u9fff]+", "", name)
    return bool(META.match(stripped))


def safe_name(name):
    name = re.sub(r"[\x00-\x1f\x7f\u202a-\u202e\u2066-\u2069]", " ", str(name))
    name = re.sub(
        r"\b[\w+.-]+://\S+|(?i:(?:token|password|pass|secret|uuid)=\S+)", "[已隐藏]", name
    )
    name = re.sub(r"\b[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}\b", "[已隐藏]", name)
    return name.strip()[:240]


def active_config(root, live, notices):
    try:
        index = read_yaml(root / "profiles.yaml")
        current = next(
            (
                p
                for p in index.get("items", [])
                if isinstance(p, dict) and p.get("uid") and p.get("uid") == index.get("current")
            ),
            None,
        )
        path = inside(root / "profiles", current.get("file")) if current else None
        raw = read_yaml(path) if path else {}
        if raw.get("proxies") or raw.get("proxy-providers"):
            return raw
    except (OSError, ValueError, yaml.YAMLError, TypeError):
        pass
    notices.append("未读到独立订阅原文，已使用 Clash Verge 当前生效配置。")
    return live


def parse_profile(root, core):
    try:
        live = read_yaml(root / "clash-verge.yaml")
    except (OSError, ValueError, yaml.YAMLError):
        raise Problem("运行配置读取失败。请在 Clash Verge 中重新应用订阅后重试。") from None
    notices, nodes, skipped = [], [], 0
    raw = active_config(root, live, notices)
    active = {p.get("name"): p for p in live.get("proxies") or [] if isinstance(p, dict)}

    def add(items, source, overrides=None):
        nonlocal skipped
        if not isinstance(items, list):
            return
        for item in items:
            if not isinstance(item, dict) or not item.get("name") or not item.get("type"):
                continue
            name = str(item["name"])
            protocol = str(item["type"]).lower()
            if protocol in BUILTINS:
                continue
            if is_notice(name):
                skipped += 1
                continue
            config = dict(item)
            match = active.get(name)
            if (
                source == "当前订阅"
                and match
                and all(match.get(k) == item.get(k) for k in ("server", "port", "type"))
            ):
                config.update(match)
            if isinstance(overrides, dict):
                name = (
                    str(overrides.get("additional-prefix", ""))
                    + name
                    + str(overrides.get("additional-suffix", ""))
                )
                for k in (
                    "udp",
                    "tfo",
                    "mptcp",
                    "skip-cert-verify",
                    "dialer-proxy",
                    "ip-version",
                    "interface-name",
                    "routing-mark",
                    "tls",
                    "sni",
                    "servername",
                ):
                    if k in overrides:
                        config[k] = overrides[k]
            idx = len(nodes) + 1
            nodes.append(
                Node(
                    idx,
                    safe_name(name) or f"节点 {idx}",
                    source,
                    safe_name(protocol.upper())[:24],
                    config,
                )
            )

    add(raw.get("proxies"), "当前订阅")
    for i, (key, provider) in enumerate((raw.get("proxy-providers") or {}).items(), 1):
        label = f"代理集 {i}"
        if not isinstance(provider, dict):
            notices.append(f"{label} 格式无法读取。")
            continue
        effective = (live.get("proxy-providers") or {}).get(key, {})
        payload = provider.get("payload")
        path = inside(root, effective.get("path") or provider.get("path"))
        if path:
            try:
                payload = read_yaml(path).get("proxies") or payload
            except (OSError, ValueError, yaml.YAMLError):
                pass
        if not isinstance(payload, list) or not payload:
            notices.append(f"{label} 缺少可读取的本地节点。请在 Clash Verge 更新该代理集。")
            continue
        add(payload, label, effective.get("override") or provider.get("override"))
    if not nodes:
        raise Problem("没有可测节点。请在 Clash Verge 更新当前订阅或代理集。" + " ".join(notices))
    dns = live.get("dns") or {}
    return Profile(
        root, core, nodes, skipped, notices, bool((live.get("tun") or {}).get("enable")), dns
    )


def load_profile(folder=None, binary=None):
    return parse_profile(*installation(folder, binary))


def live_proxy(profile):
    conf = read_yaml(profile.folder / "clash-verge.yaml")
    port = int(conf.get("mixed-port") or conf.get("port") or 0)
    if not 1 <= port <= 65535 or conf.get("authentication"):
        raise Problem("当前模式需要 Clash 已启用无需鉴权的本地混合端口或 HTTP 端口。")
    return "http://127.0.0.1:" + str(port)
