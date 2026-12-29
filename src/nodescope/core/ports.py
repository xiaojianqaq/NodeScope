"""Operations supplied by the composition root, replaceable in offline tests."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from threading import Event

from .models import Node, Profile


@dataclass(frozen=True, slots=True)
class Services:
    load_profile: Callable[[], Profile]
    ensure_component: Callable[[str], Path]
    physical_interface: Callable[[], str]
    probe_node: Callable[[Profile, Node | None, str, dict, Event], dict]
    diagnose: Callable[[str, list[int], Event, str, bool], str]
    save_reports: Callable[[Path, dict], str]
    ensure_security: Callable[[], Path] | None = None
