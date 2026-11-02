from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest

from sagebox.db import Database
from sagebox.inventory import InventoryService
from sagebox.secrets import MemorySecretStore, set_secret_store


@pytest.fixture(autouse=True)
def tmp_data_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Every test gets its own data directory, so none can touch the real one."""
    path = tmp_path / "data"
    monkeypatch.setenv("SAGEBOX_DATA_DIR", str(path))
    return path


@pytest.fixture(autouse=True)
def secret_store() -> Iterator[MemorySecretStore]:
    """Every test gets an in-memory keychain, so none can touch the real one."""
    store = MemorySecretStore()
    set_secret_store(store)
    yield store
    set_secret_store(None)


@pytest.fixture
def db(tmp_data_dir: Path) -> Database:
    tmp_data_dir.mkdir(parents=True, exist_ok=True)
    return Database(tmp_data_dir / "test.db")


@pytest.fixture
def inventory(db: Database, secret_store: MemorySecretStore) -> InventoryService:
    return InventoryService(db, secret_store)
