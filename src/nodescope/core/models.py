"""Configuration objects are private. Only row() is suitable for a report."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path


class Problem(Exception):
    """Only explicit, non-secret messages may cross the UI boundary."""


@dataclass
class Node:
    id: int
    name: str
    source: str
    protocol: str
    config: dict = field(repr=False)


@dataclass
class Profile:
    folder: Path
    core: Path
    nodes: list[Node]
    skipped: int
    notices: list[str]
    tun: bool
    dns: dict = field(repr=False)


def now():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def row(node=None):
    return {
        "id": node.id if node else 0,
        "name": node.name if node else "当前 Clash · 按现有规则分流",
        "protocol": node.protocol if node else "LIVE",
        "source": node.source if node else "当前配置",
        "state": "ready",
        "stacks": {},
        "routes": {},
        "time": "",
        "error": "",
    }
