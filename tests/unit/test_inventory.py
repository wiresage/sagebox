from __future__ import annotations

import pytest
from pydantic import ValidationError

from sagebox.db import Database
from sagebox.inventory import DuplicateTitle, InventoryService, RouterCreate, RouterNotFound, RouterUpdate
from sagebox.secrets import MemorySecretStore, router_password_name


def make(title: str = "Lab A", host: str = "127.0.0.1", **extra: object) -> RouterCreate:
    return RouterCreate(title=title, host=host, **extra)  # type: ignore[arg-type]


def test_create_and_read_back(inventory: InventoryService, secret_store: MemorySecretStore) -> None:
    router = inventory.create(make(port=2222, password="pw", tags=["lab", "Lab", " eu "], region="NL"))
    assert router.title == "Lab A"
    assert router.port == 2222
    assert router.username == "admin"
    assert router.tags == ["lab", "eu"]  # trimmed and de-duplicated ignoring case
    assert router.has_password is True
    assert router.host_key_fingerprint is None
    assert secret_store.get(router_password_name(router.id)) == "pw"
    assert inventory.get(router.id) == router
    assert inventory.password(router.id) == "pw"


def test_password_is_not_in_the_record(inventory: InventoryService, db: Database) -> None:
    router = inventory.create(make(password="top-secret"))
    assert "top-secret" not in router.model_dump_json()
    with db.connect() as conn:
        dump = "\n".join(str(tuple(row)) for row in conn.execute("SELECT * FROM routers"))
    assert "top-secret" not in dump


def test_titles_are_unique_ignoring_case(inventory: InventoryService) -> None:
    inventory.create(make("Lab A"))
    with pytest.raises(DuplicateTitle):
        inventory.create(make("lab a", host="10.0.0.2"))


def test_find_by_id_or_title(inventory: InventoryService) -> None:
    router = inventory.create(make("Branch NL"))
    assert inventory.find("branch nl").id == router.id
    assert inventory.find(router.id).id == router.id
    with pytest.raises(RouterNotFound, match="Saved routers: Branch NL"):
        inventory.find("nope")


def test_list_is_sorted_by_title(inventory: InventoryService) -> None:
    for title in ("b", "A", "c"):
        inventory.create(make(title, host=f"10.0.0.{ord(title) % 200}"))
    assert [r.title for r in inventory.list()] == ["A", "b", "c"]


def test_update_changes_only_what_is_given(inventory: InventoryService) -> None:
    router = inventory.create(make(password="old", region="NL", notes="n"))
    updated = inventory.update(router.id, RouterUpdate(title="Renamed", tags=["x"]))
    assert updated.title == "Renamed"
    assert updated.tags == ["x"]
    assert updated.region == "NL"
    assert updated.notes == "n"
    assert inventory.password(router.id) == "old"


def test_update_password_set_and_clear(inventory: InventoryService) -> None:
    router = inventory.create(make())
    assert inventory.update(router.id, RouterUpdate(password="new")).has_password is True
    assert inventory.password(router.id) == "new"
    assert inventory.update(router.id, RouterUpdate(password="")).has_password is False
    assert inventory.password(router.id) == ""


def test_update_to_a_taken_title_fails(inventory: InventoryService) -> None:
    inventory.create(make("one"))
    two = inventory.create(make("two", host="10.0.0.2"))
    with pytest.raises(DuplicateTitle):
        inventory.update(two.id, RouterUpdate(title="ONE"))


def test_changing_the_address_forgets_the_pinned_host_key(inventory: InventoryService) -> None:
    router = inventory.create(make())
    inventory.set_host_key(router.id, "SHA256:abc")
    assert inventory.get(router.id).host_key_fingerprint == "SHA256:abc"
    inventory.update(router.id, RouterUpdate(notes="only a note"))
    assert inventory.get(router.id).host_key_fingerprint == "SHA256:abc"
    inventory.update(router.id, RouterUpdate(host="10.9.9.9"))
    assert inventory.get(router.id).host_key_fingerprint is None


def test_delete_removes_the_record_and_the_secret(inventory: InventoryService, secret_store: MemorySecretStore) -> None:
    router = inventory.create(make(password="pw"))
    inventory.delete(router.id)
    assert inventory.list() == []
    assert secret_store.get(router_password_name(router.id)) is None
    with pytest.raises(RouterNotFound):
        inventory.get(router.id)


@pytest.mark.parametrize("host", ["", " ", "bad host", "-bad.example", "a" * 300, "http://x", "10.0.0.1:22"])
def test_bad_hosts_are_rejected(host: str) -> None:
    with pytest.raises(ValidationError):
        make(host=host)


@pytest.mark.parametrize("host", ["192.168.88.1", "router.example.com", "fe80::1", "[2001:db8::1]", "localhost"])
def test_good_hosts_are_accepted(host: str) -> None:
    assert make(host=host).host == host.strip("[]")


def test_validation_errors_do_not_echo_the_password() -> None:
    with pytest.raises(ValidationError) as info:
        RouterCreate(title="x", host="bad host", password="never-print-me")
    assert "never-print-me" not in str(info.value)


def test_port_and_title_limits() -> None:
    with pytest.raises(ValidationError):
        make(port=0)
    with pytest.raises(ValidationError):
        make(port=70000)
    with pytest.raises(ValidationError):
        make(title="  ")
