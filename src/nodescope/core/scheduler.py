"""Bounded rolling queue. No GUI, OS or component imports."""

import concurrent.futures as futures
import threading
import time
from collections import deque

from .models import Problem, now, row
from .options import network_budget, wants_platforms
from .ports import Services


def needs_recovery(n, result, opts):
    """Only reschedule a total routing failure, never a site's No/Timeout."""
    stacks = list(result["stacks"].values())
    return (
        n is not None
        and opts.get("recover", True)
        and opts["echo"]
        and not opts["routes"]
        and opts["samples"] == 1
        and result["state"] == "done"
        and not result["error"]
        and len(stacks) == len(opts["families"])
        and all(not s["samples"] and not s["checks"] for s in stacks)
    )


def scan(services: Services, profile, nodes, opts, stop, update, local):
    tunneled = any(nodes) and profile.tun
    iface = services.physical_interface() if tunneled else ""
    if tunneled and not iface and (opts["echo"] or wants_platforms(opts)):
        raise Problem("TUN 已启用但未定位物理出口，已暂停批量检测以避免重复代理。")
    workers, platforms = network_budget(opts, len(nodes))
    task_options = dict(opts, platformWorkers=platforms)
    if opts.get("nodeSecurity"):
        # Keep the rolling node queue. The larger isolated components have a
        # separate memory budget shared by both families within this round.
        task_options["_vmSlots"] = threading.BoundedSemaphore(
            min(4, workers * len(opts["families"]))
        )

    def run(n, prior):
        if stop.is_set():
            return None
        start = time.monotonic()
        started = now()
        update(dict(row(n), state="busy", started=started, rechecked=prior is not None))
        try:
            config = task_options if prior is None else dict(task_options, _recovery=True)
            result = services.probe_node(profile, n, iface, config, stop)
        except Exception:
            # A failure in one node must not stop or relabel its peers.
            result = dict(
                row(n),
                state="stopped" if stop.is_set() else "done",
                time=now(),
                error="该节点检测失败，已保留其他节点的结果。",
            )
        elapsed = time.monotonic() - start
        if prior is not None:
            elapsed += prior["seconds"]
            started = prior["started"]
        return dict(result, started=started, seconds=round(elapsed, 2), rechecked=prior is not None)

    # Keep only active work in the executor. As soon as one slot frees, start
    # another node without waiting for the rest of a batch to finish.
    # Put retries behind a different group of nodes. Only one retry may occupy
    # a slot at a time, and it always starts a fresh isolated core. Never count
    # a node twice or merge a previous exit with a new node's platform data.
    queue = deque(nodes)
    pending = deque()
    dispatched = 0
    with futures.ThreadPoolExecutor(workers, thread_name_prefix="region-node") as pool:
        active = {}
        while True:
            while not stop.is_set() and len(active) < workers:
                recovering = any(prior is not None for _, prior in active.values())
                if pending and not recovering and (not queue or dispatched >= pending[0][0]):
                    _, node, prior = pending.popleft()
                elif queue:
                    node, prior = queue.popleft(), None
                    dispatched += 1
                else:
                    break
                active[pool.submit(run, node, prior)] = (node, prior)
            if not active:
                break
            completed, _ = futures.wait(active, return_when=futures.FIRST_COMPLETED)
            for task in completed:
                n, prior = active.pop(task)
                result = task.result()
                if result is None:
                    continue
                if prior is None and not stop.is_set() and needs_recovery(n, result, opts):
                    pending.append((dispatched + workers, n, result))
                    update(dict(result, state="queued", awaitingRecovery=True))
                else:
                    update(result)
    for name in opts["modules"]:
        if stop.is_set():
            return
        local(name, "执行中…")
        try:
            body = services.diagnose(name, opts["families"], stop, opts["location"], opts["nearby"])
        except Problem as exc:
            body = str(exc)
        except Exception:
            body = "组件未能完成。"
        local(name, body)
