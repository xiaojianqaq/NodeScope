"""Combine a node session, family-specific gateway and platform checks."""

import concurrent.futures as futures
from contextlib import nullcontext

from ..components.diagnostics import trace, trace_label
from ..components.unlocktests import run_ut
from ..core.models import Problem, now, row
from ..core.options import wants_platforms
from ..providers.clash_verge import live_proxy
from . import gateway as route
from .mihomo import isolated_core


def stack_probe(proxy, fam, opts, stop, live=False):
    result = {
        "before": {},
        "after": {},
        "samples": [],
        "checks": [],
        "error": "",
        "contacted": 0,
        "dnsFailed": 0,
        "binding": "按域名分流" if live else "出口未核实",
        "strict": not live,
    }

    def sample(key):
        reading = (
            route.echo(proxy, fam, stop, timeout=10)
            if opts.get("_recovery")
            else route.echo(proxy, fam, stop)
        )
        result[key] = reading
        if reading.get("ip"):
            result["samples"].append(reading["ip"])

    if opts["echo"]:
        sample("before")
    asked = wants_platforms(opts)
    if asked and opts["echo"] and not live and not result["before"].get("ip") and not stop.is_set():
        # Route check failed on all three providers. Retry before starting a potentially
        # expensive batch. Do not convert an absent route to 41 false bans.
        if not opts.get("_recovery"):
            sample("before")
        if not result["before"].get("ip"):
            result["error"] = "未确认 IPv" + str(fam) + " 出口，已跳过此协议的平台测试"
            return result
    if asked and not stop.is_set():
        try:
            with route.gateway(proxy, fam, stop, strict=not live) as gate:
                try:
                    result["checks"] = run_ut(opts, fam, gate, stop)
                finally:
                    result["contacted"] = len(gate.hosts)
                    result["dnsFailed"] = len(gate.failures)
        except Problem as e:
            result["error"] = str(e)
        except OSError:
            result["error"] = "本机回环接口或组件不可用"
        except Exception:
            result["error"] = "平台检测异常，未取得可靠数据"
    if asked and opts["echo"] and not stop.is_set():
        sample("after")
    if not live and opts["echo"]:
        a = result["before"].get("ip")
        b = result["after"].get("ip")
        if a and b:
            result["binding"] = "前后回显一致" if a == b else "前后出口不同"
        elif a or b:
            result["binding"] = "单次回显"
    if not result["samples"] and opts["echo"] and not result["error"]:
        result["error"] = "未确认 IPv" + str(fam) + " 出口"
    return result


def node_probe(profile, node, iface, opts, stop):
    r = row(node)
    r["state"] = "busy"
    try:
        if opts["echo"] or wants_platforms(opts):
            for i in range(opts["samples"] if opts["echo"] else 1):
                if stop.is_set():
                    break
                if i and not node:
                    break
                cfg = (
                    isolated_core(profile, [node], iface, stop)
                    if node
                    else nullcontext({0: live_proxy(profile)})
                )
                with cfg as proxies, futures.ThreadPoolExecutor(2) as pool:
                    proxy = proxies[r["id"]]
                    if i == 0:
                        jobs = {
                            str(v): pool.submit(stack_probe, proxy, v, opts, stop, node is None)
                            for v in opts["families"]
                        }
                        for key, job in jobs.items():
                            r["stacks"][key] = job.result()
                    else:
                        jobs = {
                            str(v): pool.submit(route.echo, proxy, v, stop)
                            for v in opts["families"]
                        }
                        for key, job in jobs.items():
                            ip = job.result()["ip"]
                            if ip:
                                r["stacks"][key]["samples"].append(ip)
                    if stop.is_set():
                        break
        for name in opts["routes"]:
            if stop.is_set():
                break
            label = trace_label(name)
            try:
                r["routes"][label] = trace(name, node.config.get("server"), stop)
            except Problem as err:
                r["routes"][label] = str(err)
            except Exception:
                r["routes"][label] = "系统路由工具未能完成。"
    except Problem as e:
        r["error"] = str(e)
    except Exception:
        r["error"] = "此节点执行异常，未切换为直连。"
    r["state"] = "stopped" if stop.is_set() else "done"
    r["time"] = now()
    return r
