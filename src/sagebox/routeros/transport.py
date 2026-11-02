"""SSH connections to a router: host key checking, authentication, and a few shared helpers.

The host key is checked before any credential is sent: a key that is not pinned yet raises :class:`HostKeyUnknown` (the UI asks
the user to confirm the fingerprint, trust on first use), a different key raises :class:`HostKeyMismatch`.
"""

from __future__ import annotations

import base64
import hashlib
import socket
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


def _start(endpoint: Endpoint, timeout: float) -> paramiko.Transport:
    try:
        sock = socket.create_connection((endpoint.host, endpoint.port), timeout=timeout)
    except OSError as exc:
        raise RouterConnectionError(f"Could not connect to {endpoint.host}:{endpoint.port}: {exc.strerror or exc}") from exc
    transport = paramiko.Transport(sock)
    transport.banner_timeout = timeout
    transport.auth_timeout = timeout
    try:
        transport.start_client(timeout=timeout)
    except (paramiko.SSHException, EOFError, OSError) as exc:
        transport.close()
        raise RouterConnectionError(f"{endpoint.host}:{endpoint.port} did not complete the SSH handshake: {exc}") from exc
    return transport


def fetch_host_key(host: str, port: int, timeout: float = CONNECT_TIMEOUT) -> tuple[str, str]:
    """Read the host key a router presents, without sending any credential. Returns (key type, fingerprint)."""
    transport = _start(Endpoint(host, port, ""), timeout)
    try:
        key = transport.get_remote_server_key()
        return key.get_name(), fingerprint(key)
    finally:
        transport.close()


def open_transport(endpoint: Endpoint, timeout: float = CONNECT_TIMEOUT) -> paramiko.Transport:
    """Connect, verify the host key against the pin, then authenticate. Credentials are never sent to an unverified key."""
    transport = _start(endpoint, timeout)
    try:
        key = transport.get_remote_server_key()
        actual = fingerprint(key)
        if endpoint.pinned_fingerprint is None:
            raise HostKeyUnknown(endpoint.host, endpoint.port, key.get_name(), actual)
        if actual != endpoint.pinned_fingerprint:
            raise HostKeyMismatch(endpoint.host, endpoint.port, endpoint.pinned_fingerprint, actual)
        try:
            transport.auth_password(endpoint.username, endpoint.password)
        except paramiko.AuthenticationException as exc:
            raise AuthenticationFailed(f"{endpoint.host}:{endpoint.port} rejected the user name or password.") from exc
        except (paramiko.SSHException, EOFError, OSError) as exc:
            raise RouterConnectionError(f"Login to {endpoint.host}:{endpoint.port} failed: {exc}") from exc
        transport.set_keepalive(KEEPALIVE_SECONDS)
        return transport
    except BaseException:
        transport.close()
        raise
