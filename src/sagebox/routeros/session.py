"""A persistent SSH session to one router.

One paramiko transport is kept open (with keepalives) and every query opens a short-lived exec channel on it, so a dashboard
that polls every two seconds does not pay for a new login each time. The host key is checked before any credential is sent:
a key that is not pinned yet raises :class:`HostKeyUnknown` (the UI asks the user to confirm the fingerprint), a different
key raises :class:`HostKeyMismatch`.

Interactive channels (the terminal and the Safe Mode shell) use their own transport so that closing them never disturbs reads.
"""

from __future__ import annotations

import contextlib
import io
import json
import re
import threading
import uuid
from collections.abc import Mapping
from typing import Any

import paramiko

from sagebox.routeros import commands
from sagebox.routeros.commands import WhereValue
from sagebox.routeros.errors import (
    CommandFailed,
    RouterConnectionError,
    RouterOSError,
    UnsupportedRouterOS,
)
from sagebox.routeros.importer import ImportReport, dry_run_command, parse_dry_run
from sagebox.routeros.models import RouterInfo, RowsResult, info_from
from sagebox.routeros.safe_mode import SafeModeShell
from sagebox.routeros.terminal import TerminalChannel
from sagebox.routeros.transport import Endpoint, decode_output, open_transport

COMMAND_TIMEOUT = 60.0

_FILE_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")


class RouterSession:
    """Reads from one router. Thread-safe: queries from several threads share the transport."""

    def __init__(self, endpoint: Endpoint, *, command_timeout: float = COMMAND_TIMEOUT) -> None:
        self.endpoint = endpoint
        self._command_timeout = command_timeout
        self._transport: paramiko.Transport | None = None
        self._lock = threading.Lock()
        #: The steps of the last connection attempt, one line each (see ``transport.note``).
        self.log: list[str] = []

    # connection -------------------------------------------------------------------------------------------------------

    def connect(self) -> None:
        with self._lock:
            self.log = []
            try:
                self._ensure_locked()
            except RouterOSError as exc:
                exc.log = tuple(self.log)
                raise

    def _ensure_locked(self) -> paramiko.Transport:
        if self._transport is None or not self._transport.is_active():
            self._drop_locked()
            self._transport = open_transport(self.endpoint, log=self.log)
        return self._transport

    def _drop_locked(self) -> None:
        if self._transport is not None:
            self._transport.close()
            self._transport = None

    def close(self) -> None:
        with self._lock:
            self._drop_locked()

    @property
    def connected(self) -> bool:
        transport = self._transport
        return transport is not None and transport.is_active()

    # raw commands -----------------------------------------------------------------------------------------------------

    def run(self, command: str, timeout: float | None = None) -> str:
        """Run one command on an exec channel and return what it printed. Reconnects once if the transport died."""
        for attempt in (1, 2):
            with self._lock:
                transport = self._ensure_locked()
            try:
                return self._exec(transport, command, timeout or self._command_timeout)
            except (paramiko.SSHException, EOFError, OSError) as exc:
                with self._lock:
                    self._drop_locked()
                if attempt == 2:
                    raise RouterConnectionError(f"The connection to {self.endpoint.host} dropped: {exc}") from exc
        raise AssertionError("unreachable")

    @staticmethod
    def _exec(transport: paramiko.Transport, command: str, timeout: float) -> str:
        channel = transport.open_session(timeout=timeout)
        try:
            channel.settimeout(timeout)
            channel.exec_command(command)
            out = channel.makefile("rb").read()
            err = channel.makefile_stderr("rb").read()
        except TimeoutError as exc:  # socket.timeout is an alias of TimeoutError
            raise RouterConnectionError(f"The router did not answer within {timeout:g} seconds.") from exc
        finally:
            channel.close()
        text = decode_output(out)
        return text if text or not err else decode_output(err)

    def run_json(self, script: str) -> Any:
        """Run a script that prints JSON (see ``commands``). A non-JSON answer is RouterOS's error message."""
        text = self.run(script).strip()
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            if "serialize" in text.lower() or text.startswith("bad command name") or "no such command" in text.lower():
                raise UnsupportedRouterOS(
                    "This router cannot answer in JSON because its RouterOS has no :serialize command. "
                    "SageBox needs a RouterOS 7 release that has it, so update the router."
                ) from None
            raise CommandFailed(text[:500] or "The router returned nothing.") from None

    # typed reads ------------------------------------------------------------------------------------------------------

    def read_rows(
        self,
        menu: str,
        *,
        where: Mapping[str, WhereValue] | None = None,
        limit: int | None = None,
        tail: bool = False,
    ) -> RowsResult:
        data = self.run_json(commands.read_rows(menu, where=where, limit=limit, tail=tail))
        if not isinstance(data, dict):
            raise CommandFailed("Unexpected answer from the router.")
        rows = data.get("rows") or []  # an empty menu comes back as null
        return RowsResult(total=int(data.get("total", len(rows))), rows=list(rows))

    def read_single(self, menu: str) -> dict[str, Any]:
        data = self.run_json(commands.read_single(menu))
        if isinstance(data, list):  # a few menus answer with a one element list
            data = data[0] if data else {}
        if not isinstance(data, dict):
            raise CommandFailed("Unexpected answer from the router.")
        return data

    def read_plain(self, menu: str) -> list[dict[str, Any]]:
        data = self.run_json(commands.read_plain(menu))
        items = data if isinstance(data, list) else [data]
        return [item for item in items if isinstance(item, dict)]

    def monitor_all_traffic(self) -> list[dict[str, Any]]:
        data = self.run_json(commands.monitor_all_traffic())
        items = data if isinstance(data, list) else [data]
        return [item for item in items if isinstance(item, dict)]

    def monitor_traffic(self, interface: str) -> dict[str, Any]:
        data = self.run_json(commands.monitor_traffic(interface))
        if isinstance(data, list):
            data = data[0] if data else {}
        return data if isinstance(data, dict) else {}

    def info(self) -> RouterInfo:
        return info_from(self.read_single("/system/resource"), self.read_single("/system/identity"))

    # scripts and files ------------------------------------------------------------------------------------------------

    def upload_file(self, name: str, data: bytes) -> None:
        """Put a file in the router's file store over SFTP. The SSH user needs the ``ftp`` policy for this."""
        if not _FILE_NAME.fullmatch(name):
            raise ValueError(f"not a valid file name: {name!r}")
        with self._lock:
            transport = self._ensure_locked()
        try:
            sftp = paramiko.SFTPClient.from_transport(transport)
        except paramiko.SSHException as exc:
            if "channel closed" in str(exc).lower():
                raise CommandFailed(
                    "The router refused the file transfer. RouterOS serves SFTP only to users whose group has the 'ftp' "
                    "policy (other commands do not need it)."
                ) from exc
            raise RouterConnectionError(f"Could not open SFTP on {self.endpoint.host}: {exc}") from exc
        if sftp is None:
            raise RouterConnectionError(f"Could not open SFTP on {self.endpoint.host}.")
        try:
            sftp.putfo(io.BytesIO(data), name)
        except (OSError, paramiko.SSHException) as exc:
            raise CommandFailed(f"Could not upload {name}: {exc}") from exc
        finally:
            sftp.close()

    def remove_file(self, name: str) -> None:
        if not _FILE_NAME.fullmatch(name):
            raise ValueError(f"not a valid file name: {name!r}")
        self.run(f"/file remove {name}")

    def check_script(self, text: str) -> ImportReport:
        """Ask the router itself whether it can parse a script (``/import ... dry-run``). Nothing is executed.

        This checks command names and parameter names with line and column. It does not check values.
        """
        name = f"sagebox-check-{uuid.uuid4().hex[:10]}.rsc"
        self.upload_file(name, normalise_script(text).encode("utf-8"))
        try:
            return parse_dry_run(self.run(dry_run_command(name)))
        finally:
            with contextlib.suppress(RouterOSError):  # a leftover check file is harmless and recognisable by its name
                self.remove_file(name)

    def open_safe_mode(self) -> SafeModeShell:
        """A new console on its own connection, with Safe Mode taken. Close it to revert, call ``commit`` to keep."""
        return SafeModeShell.open(self.endpoint)

    def open_terminal(self, cols: int = 120, rows: int = 32) -> TerminalChannel:
        return TerminalChannel.open(self.endpoint, cols, rows)


def normalise_script(text: str) -> str:
    """Line ends as ``\\n`` and exactly one at the end, as RouterOS reads them."""
    return text.replace("\r\n", "\n").replace("\r", "\n").rstrip("\n") + "\n"
