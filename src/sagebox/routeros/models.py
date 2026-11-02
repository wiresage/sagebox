"""Plain data returned by the RouterOS layer."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

_VERSION = re.compile(r"^(\d+)\.(\d+)(?:\.(\d+))?")


def parse_version(text: str) -> tuple[int, int, int]:
    """``7.25 (stable)`` becomes ``(7, 25, 0)``; ``7.23.8 (long-term)`` becomes ``(7, 23, 8)``. Unparseable text is ``(0, 0, 0)``."""
    match = _VERSION.match(text.strip())
    if not match:
        return (0, 0, 0)
    return (int(match.group(1)), int(match.group(2)), int(match.group(3) or 0))


@dataclass(frozen=True)
class RowsResult:
    """The rows of a menu, and how many items it holds in total (rows can be fewer when a limit applied)."""

    total: int
    rows: list[dict[str, Any]] = field(default_factory=list)

    @property
    def truncated(self) -> bool:
        return self.total > len(self.rows)


@dataclass(frozen=True)
class RouterInfo:
    """What the dashboard shows about a router."""

    identity: str
    version: str
    board_name: str
    architecture: str
    uptime: str
    cpu_load: int
    cpu_count: int
    total_memory: int
    free_memory: int
    total_disk: int
    free_disk: int

    @property
    def version_tuple(self) -> tuple[int, int, int]:
        return parse_version(self.version)

    @property
    def memory_used_percent(self) -> int:
        if self.total_memory <= 0:
            return 0
        return round(100 * (self.total_memory - self.free_memory) / self.total_memory)

    def to_dict(self) -> dict[str, Any]:
        return {
            "identity": self.identity,
            "version": self.version,
            "board_name": self.board_name,
            "architecture": self.architecture,
            "uptime": self.uptime,
            "cpu_load": self.cpu_load,
            "cpu_count": self.cpu_count,
            "total_memory": self.total_memory,
            "free_memory": self.free_memory,
            "memory_used_percent": self.memory_used_percent,
            "total_disk": self.total_disk,
            "free_disk": self.free_disk,
        }


def to_int(value: Any, default: int = 0) -> int:
    """RouterOS numbers arrive as JSON numbers or, with the no-string-conversion option, as strings."""
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def info_from(resource: dict[str, Any], identity: dict[str, Any]) -> RouterInfo:
    return RouterInfo(
        identity=str(identity.get("name", "")),
        version=str(resource.get("version", "")),
        board_name=str(resource.get("board-name", "")),
        architecture=str(resource.get("architecture-name", "")),
        uptime=str(resource.get("uptime", "")),
        cpu_load=to_int(resource.get("cpu-load")),
        cpu_count=to_int(resource.get("cpu-count"), 1),
        total_memory=to_int(resource.get("total-memory")),
        free_memory=to_int(resource.get("free-memory")),
        total_disk=to_int(resource.get("total-hdd-space")),
        free_disk=to_int(resource.get("free-hdd-space")),
    )
