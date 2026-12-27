"""The resource figures of the dashboard, beyond identity and version.

Every part is read on its own: a router that lacks one (a CHR has no sensors) or a user who may not read it loses that part only.
A lost connection is not swallowed.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, TypeVar

from sagebox.routeros.api import RouterAPI
from sagebox.routeros.errors import RouterConnectionError, RouterOSError
from sagebox.routeros.models import to_int

T = TypeVar("T")


def _part(read: Callable[[], T], otherwise: T) -> T:
    try:
        return read()
    except RouterConnectionError:
        raise
    except RouterOSError:
        return otherwise


def _optional(value: Any) -> int | None:
    return None if value in (None, "") else to_int(value)


def read_metrics(api: RouterAPI) -> dict[str, Any]:
    resource: dict[str, Any] = _part(lambda: api.read_single("/system/resource"), {})
    tracking: dict[str, Any] = _part(lambda: api.read_single("/ip/firewall/connection/tracking"), {})
    none: list[dict[str, Any]] = []
    cpus = _part(lambda: api.read_rows("/system/resource/cpu").rows, none)
    health = _part(lambda: api.read_plain("/system/health"), none)
    traffic = _part(api.monitor_all_traffic, none)
    return {
        "cpu_frequency": _optional(resource.get("cpu-frequency")),
        "bad_blocks": None if resource.get("bad-blocks") in (None, "") else str(resource["bad-blocks"]),
        "written_sectors": _optional(resource.get("write-sect-total")),
        "cpus": [
            {
                "name": str(row.get("cpu", "")),
                "load": to_int(row.get("load")),
                "irq": to_int(row.get("irq")),
                "disk": to_int(row.get("disk")),
            }
            for row in cpus
        ],
        "health": [
            {"name": str(row["name"]), "value": str(row.get("value", "")), "unit": str(row.get("type", ""))}
            for row in health
            if row.get("name")
        ],
        "connections": _optional(tracking.get("total-entries")),
        "max_connections": _optional(tracking.get("max-entries")),
        "interfaces": [
            {
                "name": str(row.get("name", "")),
                "rx": to_int(row.get("rx-bits-per-second")),
                "tx": to_int(row.get("tx-bits-per-second")),
                "errors": to_int(row.get("rx-errors-per-second")) + to_int(row.get("tx-errors-per-second")),
                "drops": to_int(row.get("rx-drops-per-second")) + to_int(row.get("tx-drops-per-second")),
            }
            for row in traffic
        ],
    }
