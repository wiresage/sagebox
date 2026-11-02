"""A tiny SSH server for tests, built on paramiko's server side.

It accepts one user and password, answers exec requests from a table (or a callable) and can swap its host key, which is what
the session tests need: host key trust on first use, a changed key, a wrong password, JSON replies and error text.
"""

from __future__ import annotations

import socket
import threading
import time
from collections.abc import Callable

import paramiko

from sagebox.routeros.transport import Endpoint, fingerprint

Handler = Callable[[str], str]


class _Interface(paramiko.ServerInterface):
    def __init__(self, owner: FakeSSHServer) -> None:
        self._owner = owner

    def check_auth_password(self, username: str, password: str) -> int:
        ok = username == self._owner.username and password == self._owner.password
        return paramiko.AUTH_SUCCESSFUL if ok else paramiko.AUTH_FAILED

    def get_allowed_auths(self, username: str) -> str:
        return "password"

    def check_channel_request(self, kind: str, chanid: int) -> int:
        return paramiko.OPEN_SUCCEEDED if kind == "session" else paramiko.OPEN_FAILED_ADMINISTRATIVELY_PROHIBITED

    def check_channel_exec_request(self, channel: paramiko.Channel, command: bytes) -> bool:
        threading.Thread(target=self._owner.serve_exec, args=(channel, command.decode("utf-8")), daemon=True).start()
        return True


class FakeSSHServer:
    def __init__(self, username: str = "admin", password: str = "secret") -> None:
        self.username = username
        self.password = password
        self.commands: list[str] = []
        self.replies: dict[str, str] = {}
        self.handler: Handler | None = None
        self.host_key: paramiko.PKey = paramiko.ECDSAKey.generate()
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._sock.bind(("127.0.0.1", 0))
        self._sock.listen(8)
        # A timeout, because closing a listening socket does not wake an accept() that is blocked in another thread on Linux.
        self._sock.settimeout(0.2)
        self.host, self.port = self._sock.getsockname()
        self._transports: list[paramiko.Transport] = []
        self._stopping = False
        self._acceptor = threading.Thread(target=self._accept_loop, daemon=True)
        self._acceptor.start()

    @property
    def fingerprint(self) -> str:
        return fingerprint(self.host_key)

    def endpoint(self, *, pinned: str | None = None, password: str | None = None) -> Endpoint:
        return Endpoint(self.host, self.port, self.username, self.password if password is None else password, pinned)

    def rotate_host_key(self) -> None:
        self.host_key = paramiko.ECDSAKey.generate()

    def _accept_loop(self) -> None:
        while not self._stopping:
            try:
                conn, _ = self._sock.accept()
            except TimeoutError:
                continue
            except OSError:
                return
            transport = paramiko.Transport(conn)
            transport.add_server_key(self.host_key)
            self._transports.append(transport)
            try:
                transport.start_server(server=_Interface(self))
            except (paramiko.SSHException, EOFError, OSError):
                continue

    def serve_exec(self, channel: paramiko.Channel, command: str) -> None:
        self.commands.append(command)
        # paramiko answers the exec request after check_channel_exec_request returns; replying with data and closing the
        # channel before that makes the client see "Channel closed" on a fast machine.
        time.sleep(0.05)
        if self.handler is not None:
            output = self.handler(command)
        else:
            output = self.replies.get(command, f"bad command name {command[:20]} (line 1 column 1)")
        channel.sendall(output.encode("utf-8"))
        channel.send_exit_status(0)
        channel.shutdown_write()
        channel.close()

    def drop_connections(self) -> None:
        """Close every open connection (a router that rebooted or a network that dropped)."""
        for transport in self._transports:
            transport.close()
        self._transports.clear()

    def stop(self) -> None:
        self._stopping = True
        self._acceptor.join(timeout=2)
        self.drop_connections()
        self._sock.close()
