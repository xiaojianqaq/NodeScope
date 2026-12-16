"""CLI and desktop share a controller. Help and component checks need no profile."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import __version__
from .core.catalog import DEFAULT, GLOBE, MODULES
from .core.models import Problem
from .core.options import DEFAULT_WORKERS, MAX_WORKERS


def parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog="nodescope", description="NodeScope · Clash Verge 节点检测。无参数时启动桌面版。"
    )
    ap.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    actions = ap.add_mutually_exclusive_group()
    actions.add_argument("--scan", action="store_true", help="单次检测并保存本轮报告")
    actions.add_argument("--web", action="store_true", help="在本机默认浏览器中打开界面")
    actions.add_argument("--desktop", action="store_true", help="使用系统原生 WebView 窗口")
    actions.add_argument("--doctor", action="store_true", help="只检查组件，不读取订阅或联网")
    actions.add_argument(
        "--install", choices=("UnlockTests", *MODULES), nargs="+", help="显式安装指定组件并校验"
    )
    ap.add_argument("--source", type=Path, help="从本地目录导入已命名的组件，配合 --install 使用")
    scope = ap.add_mutually_exclusive_group()
    scope.add_argument("--ids", type=int, nargs="+", help="仅测选中的节点序号，从 1 开始")
    scope.add_argument("--live", action="store_true", help="沿用当前 Clash 分流")
    scope.add_argument(
        "--local", choices=MODULES, nargs="+", help="仅执行本机诊断。speedtest 会消耗流量"
    )
    selected = ap.add_mutually_exclusive_group()
    selected.add_argument(
        "--sites", nargs="+", choices=GLOBE, help="默认全部跨国平台，ChatGPT 对应 OpenAI"
    )
    selected.add_argument("--echo-only", action="store_true", help="仅核对出口，无需外部检测组件")
    ap.add_argument(
        "--family", type=int, nargs="+", choices=[4, 6], help="默认同时检测 IPv4 和 IPv6"
    )
    ap.add_argument("--out", type=Path, help="指定报告目录")
    ap.add_argument(
        "--workers",
        type=int,
        choices=range(1, MAX_WORKERS + 1),
        help=f"并发节点上限，默认 {DEFAULT_WORKERS}",
    )
    return ap


def doctor() -> int:
    from .components import registry
    from .platforms import platform_key

    print(f"NodeScope {__version__} · {platform_key()}")
    ready = True
    for name in registry.names():
        try:
            registry.component(name)
        except Problem as exc:
            if name == "UnlockTests":
                ready = False
            print(f"{name}  {exc}")
        else:
            print(f"{name}  SHA-256 OK")
    return 0 if ready else 1


def run_scan(args) -> int:
    from .wiring import controller

    session = controller(args.out)
    scope = "local" if args.local else "live" if args.live else "selected" if args.ids else "all"
    opts = {
        "sites": [] if args.echo_only or args.local else args.sites or DEFAULT,
        "families": args.family or [4, 6],
        "workers": args.workers or DEFAULT_WORKERS,
        "modules": args.local or [],
    }
    error = session.start(scope, args.ids or [], opts)
    if error:
        raise Problem(error)
    try:
        result = session.wait()
    except KeyboardInterrupt:
        session.stop()
        session.wait()
        return 130
    if result["phase"] != "done":
        raise Problem(result["error"] or "检测未完成。")
    if sys.stdout:
        print(
            f"完成 {result['count']}/{result['total']} 个节点，本机诊断 {len(result['local'])} 项。"
        )
        print(session.report_folder)
    return 0


def main(argv=None) -> int:
    ap = parser()
    args = ap.parse_args(argv)
    if args.source is not None and not args.install:
        ap.error("--source 需配合 --install 使用")
    if not args.scan and any(
        [args.ids, args.live, args.local, args.sites, args.echo_only, args.family, args.workers]
    ):
        ap.error("检测参数需配合 --scan 使用")
    if args.local and (args.sites or args.echo_only):
        ap.error("--local 与平台或出口检测不能同时使用")
    try:
        if args.doctor:
            return doctor()
        if args.install:
            from .components import registry

            for name in dict.fromkeys(args.install):
                registry.install(name, args.source)
                print(f"{name}  SHA-256 OK")
            return 0
        if args.scan:
            return run_scan(args)
        from .wiring import controller

        if args.web or (sys.platform == "linux" and not args.desktop):
            from .desktop.web import run as run_web

            return run_web(controller(args.out, remember=True))
        from .desktop.app import run

        return run(controller(args.out, remember=True))
    except Problem as exc:
        if sys.stderr:
            print(str(exc), file=sys.stderr)
        return 1
