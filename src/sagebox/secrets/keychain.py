"""The OS keychain, through ``keyring``.

Router passwords, provider API keys and the GitHub token live here and nowhere else. There is deliberately no file or database
fallback: when the machine has no usable keychain (a headless Linux box without a Secret Service, for example) saving a secret
fails with :class:`KeychainUnavailable` and the UI says why.
"""

from __future__ import annotations

from typing import Protocol

import keyring
from keyring.errors import KeyringError, PasswordDeleteError

SERVICE = "sagebox"


class KeychainUnavailable(RuntimeError):
    """The machine has no usable OS keychain, or it refused the request."""


class SecretStore(Protocol):
    def get(self, name: str) -> str | None: ...

    def set(self, name: str, value: str) -> None: ...

    def delete(self, name: str) -> None: ...


def keychain_available() -> bool:
    """Whether the OS offers a keychain that SageBox can use."""
    return keyring.get_keyring().priority >= 1


def router_password_name(router_id: str) -> str:
    return f"router:{router_id}"


def provider_key_name(provider_id: str) -> str:
    return f"provider:{provider_id}"


def github_token_name() -> str:
    return "github:token"


class MemorySecretStore:
    """Keeps secrets in memory. For tests and `sagebox serve --demo`; never for real data."""

    def __init__(self) -> None:
        self._items: dict[str, str] = {}

    def get(self, name: str) -> str | None:
        return self._items.get(name)

    def set(self, name: str, value: str) -> None:
        self._items[name] = value

    def delete(self, name: str) -> None:
        self._items.pop(name, None)


class KeyringSecretStore:
    def __init__(self, service: str = SERVICE) -> None:
        self._service = service

    def _check(self) -> None:
        backend = keyring.get_keyring()
        # keyring falls back to a backend with priority 0 (always fails) or -1 (does nothing) when the OS offers no keychain.
        if backend.priority < 1:
            raise KeychainUnavailable(
                "No OS keychain is available (Windows Credential Manager, macOS Keychain or a Secret Service such as GNOME "
                "Keyring or KWallet). SageBox does not store secrets anywhere else."
            )

    def get(self, name: str) -> str | None:
        self._check()
        try:
            return keyring.get_password(self._service, name)
        except KeyringError as exc:
            raise KeychainUnavailable(f"The keychain refused to read a secret: {exc}") from exc

    def set(self, name: str, value: str) -> None:
        self._check()
        try:
            keyring.set_password(self._service, name, value)
        except KeyringError as exc:
            raise KeychainUnavailable(f"The keychain refused to save a secret: {exc}") from exc

    def delete(self, name: str) -> None:
        self._check()
        try:
            keyring.delete_password(self._service, name)
        except PasswordDeleteError:
            return  # nothing stored under that name
        except KeyringError as exc:
            raise KeychainUnavailable(f"The keychain refused to delete a secret: {exc}") from exc


_store: SecretStore | None = None


def get_secret_store() -> SecretStore:
    global _store
    if _store is None:
        _store = KeyringSecretStore()
    return _store


def set_secret_store(store: SecretStore | None) -> None:
    """Replace the process-wide store (tests, demo mode). ``None`` restores the OS keychain."""
    global _store
    _store = store
