"""Wire real adapters in one place. Importing this module has no external effects."""

from pathlib import Path

from .components.diagnostics import diagnostics
from .components.registry import prepare_for_scan as component
from .components.security_vm import runtime as security_runtime
from .core.controller import ScanController
from .core.ports import Services
from .network.probe import node_probe
from .paths import data_home
from .platforms import host
from .providers.clash_verge import load_profile
from .reporting import save_reports


def default_services() -> Services:
    return Services(
        load_profile=load_profile,
        ensure_component=component,
        ensure_security=security_runtime,
        physical_interface=host.physical_interface,
        probe_node=node_probe,
        diagnose=diagnostics,
        save_reports=save_reports,
    )


def controller(output: Path | None = None, *, remember: bool = False) -> ScanController:
    home = data_home()
    return ScanController(
        default_services(),
        output or home / "reports",
        home / "settings" / "workers.txt" if remember else None,
    )
