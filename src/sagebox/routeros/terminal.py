"""An interactive terminal on a router, bridged to the browser's xterm.js by the web server.

Unlike the Safe Mode shell the bytes are passed through untouched: xterm.js answers the console's terminal probes itself. The
terminal is the user's own hands, so it is not subject to the change workflow (a person types every command).
"""

from __future__ import annotations

import contextlib

import paramiko

from sagebox.routeros.transport import Endpoint, open_transport


class TerminalChannel:
    def __init__(self, transport: paramiko.Transport, channel: paramiko.Channel) -> None:
        self._transport = transport
        self._channel = channel

    @classmethod
    def open(cls, endpoint: Endpoint, cols: int = 120, rows: int = 32) -> TerminalChannel:
        transport = open_transport(endpoint)
        try:
            channel = transport.open_session(timeout=10)
            channel.get_pty(term="xterm-256color", width=cols, height=rows)
            channel.invoke_shell()
            channel.settimeout(0.2)
            return cls(transport, channel)
        except BaseException:
            transport.close()
            raise

    def read(self) -> bytes | None:
        """Up to 64 KiB of output, ``b""`` if nothing arrived within the short timeout, ``None`` when the console has closed."""
        try:
            data = self._channel.recv(65536)
        except TimeoutError:  # socket.timeout is an alias of TimeoutError
            return b""
        except (OSError, EOFError):
            return None
        return data if data else None

    def write(self, data: bytes) -> None:
        with contextlib.suppress(OSError, EOFError):  # the reader notices a closed channel and ends the session
            self._channel.sendall(data)

    def resize(self, cols: int, rows: int) -> None:
        with contextlib.suppress(OSError, EOFError, paramiko.SSHException):
            self._channel.resize_pty(width=max(cols, 1), height=max(rows, 1))

    @property
    def closed(self) -> bool:
        return self._channel.closed

    def close(self) -> None:
        try:
            self._channel.close()
        finally:
            self._transport.close()
