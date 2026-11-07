"""SSH connections to a router: host key checking, authentication, and a few shared helpers.

The host key is checked before any credential is sent: a key that is not pinned yet raises :class:`HostKeyUnknown` (the UI asks
the user to confirm the fingerprint, trust on first use), a different key raises :class:`HostKeyMismatch`.
"""

from __future__ import annotations

import base64
import hashlib
import socket
import time
from dataclasses import dataclass, field

import paramiko

from sagebox.routeros.errors import (
    AuthenticationFailed,
    HostKeyMismatch,
    HostKeyUnknown,
    RouterConnectionError,
)

CONNECT_TIMEOUT = 10.0
KEEPALIVE_SECONDS = 30


@dataclass(frozen=True)
class Endpoint:
    host: str
    port: int
    username: str
    password: str = field(default="", repr=False)
    pinned_fingerprint: str | None = None


def fingerprint(key: paramiko.PKey) -> str:
    """The OpenSSH style fingerprint, ``SHA256:`` and unpadded base64."""
    digest = hashlib.sha256(key.asbytes()).digest()
    return "SHA256:" + base64.b64encode(digest).decode().rstrip("=")


def decode_output(data: bytes) -> str:
    """RouterOS may answer in UTF-8, CP1252 or Latin-1 depending on the router's locale (mikrotik-mcp issue 58)."""
    for encoding in ("utf-8", "cp1252", "latin-1"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")  # unreachable: latin-1 never fails


#: Ports a person may type by mistake because WinBox or another tool uses them. SageBox talks SSH.
_OTHER_PORTS = {
    8291: "8291 is the WinBox port.",
    8728: "8728 is the RouterOS API port.",
    8729: "8729 is the RouterOS API-SSL port.",
    80: "80 is the web (REST) port.",
    443: "443 is the HTTPS (REST) port.",
    21: "21 is the FTP port.",
    23: "23 is the Telnet port.",
}


def note(log: list[str] | None, message: str) -> None:
    """Add a line to the log of a connection attempt. The person sees the log when the attempt fails; never put a secret in it."""
    if log is not None:
        now = time.time()
        log.append(f"{time.strftime('%H:%M:%S', time.localtime(now))}.{int(now % 1 * 1000):03d}  {message}")


def _handshake_failure(endpoint: Endpoint, exc: BaseException) -> str:
    hint = f" {_OTHER_PORTS[endpoint.port]}" if endpoint.port in _OTHER_PORTS else ""
    return (
        f"{endpoint.host}:{endpoint.port} did not answer as an SSH server ({exc}).{hint} SageBox connects over SSH, which is port 22 "
        "on the router. A router in Docker often has it on another number, for example 2222."
    )


def _start(endpoint: Endpoint, timeout: float, log: list[str] | None = None) -> paramiko.Transport:
    note(log, f"Opening a TCP connection to {endpoint.host}:{endpoint.port}")
    try:
        sock = socket.create_connection((endpoint.host, endpoint.port), timeout=timeout)
    except OSError as exc:
        note(log, f"The TCP connection failed: {exc.strerror or exc}")
        hint = (
            " Nothing is listening on that port. SageBox needs the router's SSH port (22). A router in Docker has it on another number, "
            "which `docker ps` shows (for example 0.0.0.0:2222->22 means 2222)."
            if isinstance(exc, ConnectionRefusedError)
            else ""
        )
        raise RouterConnectionError(
            f"Could not connect to {endpoint.host}:{endpoint.port}: {exc.strerror or exc}.{hint}"
        ) from exc
    note(log, "TCP connection open. Waiting for the SSH banner")
    transport = paramiko.Transport(sock)
    transport.banner_timeout = timeout
    transport.auth_timeout = timeout
    try:
        transport.start_client(timeout=timeout)
        try:
            transport.get_remote_server_key()
        except paramiko.SSHException:  # start_client returns quietly when the server never sends its banner
            raise paramiko.SSHException(f"the SSH handshake did not finish within {timeout:g} seconds") from None
    except (paramiko.SSHException, EOFError, OSError) as exc:
        transport.close()
        note(log, f"No SSH handshake: {exc}")
        raise RouterConnectionError(_handshake_failure(endpoint, exc)) from exc
    note(log, f"SSH banner: {transport.remote_version}")
    return transport


def fetch_host_key(host: str, port: int, timeout: float = CONNECT_TIMEOUT) -> tuple[str, str]:
    """Read the host key a router presents, without sending any credential. Returns (key type, fingerprint)."""
    transport = _start(Endpoint(host, port, ""), timeout)
    try:
        key = transport.get_remote_server_key()
        return key.get_name(), fingerprint(key)
    finally:
        transport.close()


def open_transport(endpoint: Endpoint, timeout: float = CONNECT_TIMEOUT, log: list[str] | None = None) -> paramiko.Transport:
    """Connect, verify the host key against the pin, then authenticate. Credentials are never sent to an unverified key."""
    transport = _start(endpoint, timeout, log)
    try:
        key = transport.get_remote_server_key()
        actual = fingerprint(key)
        note(log, f"Host key {key.get_name()} {actual}")
        if endpoint.pinned_fingerprint is None:
            note(log, "This host key is not trusted yet. No login was tried")
            raise HostKeyUnknown(endpoint.host, endpoint.port, key.get_name(), actual)
        if actual != endpoint.pinned_fingerprint:
            note(log, f"This is not the trusted key ({endpoint.pinned_fingerprint}). No login was tried")
            raise HostKeyMismatch(endpoint.host, endpoint.port, endpoint.pinned_fingerprint, actual)
        note(log, f"The host key is the trusted one. Logging in as {endpoint.username}")
        try:
            transport.auth_password(endpoint.username, endpoint.password)
        except paramiko.AuthenticationException as exc:
            note(log, "The router rejected the user name or password")
            raise AuthenticationFailed(f"{endpoint.host}:{endpoint.port} rejected the user name or password.") from exc
        except (paramiko.SSHException, EOFError, OSError) as exc:
            note(log, f"The login failed: {exc}")
            raise RouterConnectionError(f"Login to {endpoint.host}:{endpoint.port} failed: {exc}") from exc
        note(log, "Login accepted")
        transport.set_keepalive(KEEPALIVE_SECONDS)
        return transport
    except BaseException:
        transport.close()
        raise
