"""Errors raised by the RouterOS layer. The API turns each into a clear message for the UI."""

from __future__ import annotations


class RouterOSError(Exception):
    """Base class."""

    #: One line per step of the connection attempt that ended in this error. The person sees it when a login fails.
    log: tuple[str, ...] = ()


class RouterConnectionError(RouterOSError):
    """The router could not be reached, did not answer in time, or the connection dropped."""


class AuthenticationFailed(RouterConnectionError):
    """The router rejected the user name or password."""


class HostKeyUnknown(RouterOSError):
    """The router's SSH host key is not pinned yet. The user must confirm the fingerprint first (trust on first use)."""

    def __init__(self, host: str, port: int, key_type: str, fingerprint: str) -> None:
        super().__init__(f"The host key of {host}:{port} is not trusted yet ({key_type} {fingerprint}).")
        self.host = host
        self.port = port
        self.key_type = key_type
        self.fingerprint = fingerprint


class HostKeyMismatch(RouterOSError):
    """The router presented a different SSH host key than the pinned one. Never connect silently."""

    def __init__(self, host: str, port: int, expected: str, actual: str) -> None:
        super().__init__(
            f"The SSH host key of {host}:{port} changed. Pinned {expected}, the router presented {actual}. "
            "Either the router was reset or replaced, or someone is intercepting the connection."
        )
        self.host = host
        self.port = port
        self.expected = expected
        self.actual = actual


class CommandFailed(RouterOSError):
    """RouterOS answered a command with an error message instead of the expected data."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class UnsupportedRouterOS(RouterOSError):
    """The router cannot answer in JSON (``:serialize`` is missing) or is not RouterOS 7."""
