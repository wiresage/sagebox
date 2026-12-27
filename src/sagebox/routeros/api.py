"""The interface the rest of SageBox uses to talk to a router.

``RouterSession`` (SSH, a real router) and ``FakeRouter`` (in memory, tests and demo mode) both implement it, so the web
server, the change engine and the agent tools never know which one they have.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Protocol

from sagebox.routeros.commands import WhereValue
from sagebox.routeros.importer import ImportReport
from sagebox.routeros.models import RouterInfo, RowsResult


class SafeModeLike(Protocol):
    """A console with RouterOS Safe Mode taken. Closing it without ``commit`` reverts every change."""

    active: bool

    def import_script(self, file_name: str, timeout: float = ...) -> ImportReport: ...

    def commit(self) -> None: ...

    def rollback(self) -> None: ...

    def close(self) -> None: ...


class TerminalLike(Protocol):
    def read(self) -> bytes | None: ...

    def write(self, data: bytes) -> None: ...

    def resize(self, cols: int, rows: int) -> None: ...

    @property
    def closed(self) -> bool: ...

    def close(self) -> None: ...


class RouterAPI(Protocol):
    def connect(self) -> None: ...

    def close(self) -> None: ...

    def info(self) -> RouterInfo: ...

    def read_rows(
        self,
        menu: str,
        *,
        where: Mapping[str, WhereValue] | None = None,
        limit: int | None = None,
        tail: bool = False,
    ) -> RowsResult: ...

    def read_single(self, menu: str) -> dict[str, Any]: ...

    def read_plain(self, menu: str) -> list[dict[str, Any]]: ...

    def monitor_all_traffic(self) -> list[dict[str, Any]]: ...

    def monitor_traffic(self, interface: str) -> dict[str, Any]: ...

    def run(self, command: str, timeout: float | None = None) -> str: ...

    def upload_file(self, name: str, data: bytes) -> None: ...

    def remove_file(self, name: str) -> None: ...

    def check_script(self, text: str) -> ImportReport: ...

    def open_safe_mode(self) -> SafeModeLike: ...

    def open_terminal(self, cols: int = ..., rows: int = ...) -> TerminalLike: ...
