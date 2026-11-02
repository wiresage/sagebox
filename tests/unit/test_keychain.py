from __future__ import annotations

from collections.abc import Iterator

import keyring
import pytest
from keyring.backend import KeyringBackend
from keyring.backends import fail
from keyring.errors import PasswordDeleteError

from sagebox.secrets import (
    KeychainUnavailable,
    KeyringSecretStore,
    MemorySecretStore,
    get_secret_store,
    github_token_name,
    provider_key_name,
    router_password_name,
    set_secret_store,
)


class FakeKeyring(KeyringBackend):
    priority = 5  # type: ignore[assignment]

    def __init__(self) -> None:
        super().__init__()
        self.items: dict[tuple[str, str], str] = {}

    def get_password(self, service: str, username: str) -> str | None:
        return self.items.get((service, username))

    def set_password(self, service: str, username: str, password: str) -> None:
        self.items[(service, username)] = password

    def delete_password(self, service: str, username: str) -> None:
        if (service, username) not in self.items:
            raise PasswordDeleteError("not found")
        del self.items[(service, username)]


@pytest.fixture
def fake_keyring() -> Iterator[FakeKeyring]:
    previous = keyring.get_keyring()
    backend = FakeKeyring()
    keyring.set_keyring(backend)
    yield backend
    keyring.set_keyring(previous)


def test_names() -> None:
    assert router_password_name("abc") == "router:abc"
    assert provider_key_name("openai") == "provider:openai"
    assert github_token_name() == "github:token"


def test_memory_store_round_trip() -> None:
    store = MemorySecretStore()
    assert store.get("x") is None
    store.set("x", "1")
    assert store.get("x") == "1"
    store.delete("x")
    store.delete("x")  # deleting twice is fine
    assert store.get("x") is None


def test_keyring_store_round_trip(fake_keyring: FakeKeyring) -> None:
    store = KeyringSecretStore()
    store.set("router:1", "secret")
    assert fake_keyring.items == {("sagebox", "router:1"): "secret"}
    assert store.get("router:1") == "secret"
    store.delete("router:1")
    store.delete("router:1")
    assert store.get("router:1") is None


def test_keyring_store_refuses_without_a_keychain() -> None:
    previous = keyring.get_keyring()
    keyring.set_keyring(fail.Keyring())
    try:
        store = KeyringSecretStore()
        with pytest.raises(KeychainUnavailable):
            store.set("router:1", "secret")
        with pytest.raises(KeychainUnavailable):
            store.get("router:1")
    finally:
        keyring.set_keyring(previous)


def test_process_wide_store_can_be_replaced() -> None:
    memory = MemorySecretStore()
    set_secret_store(memory)
    assert get_secret_store() is memory
    set_secret_store(None)
    assert isinstance(get_secret_store(), KeyringSecretStore)
