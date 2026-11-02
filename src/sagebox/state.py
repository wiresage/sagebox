"""Everything the web server shares, built once at start-up."""

from __future__ import annotations

import tempfile
from dataclasses import dataclass
from pathlib import Path

from sagebox import paths
from sagebox.connections import ConnectionManager, Factory, demo_factory, ssh_factory
from sagebox.db import Database
from sagebox.inventory import InventoryService, RouterCreate
from sagebox.secrets import MemorySecretStore, SecretStore, get_secret_store
from sagebox.secrets.redaction import Redactor


@dataclass
class AppState:
    db: Database
    secrets: SecretStore
    inventory: InventoryService
    connections: ConnectionManager
    redactor: Redactor
    demo: bool = False

    def close(self) -> None:
        self.connections.close_all()


def build_state(*, demo: bool = False, factory: Factory | None = None, database: Path | None = None) -> AppState:
    """The real app state, or with ``demo=True`` a throw-away one with fake routers and an in-memory keychain."""
    if demo:
        secrets: SecretStore = MemorySecretStore()
        db = Database(database or Path(tempfile.mkdtemp(prefix="sagebox-demo-")) / "demo.db")
    else:
        secrets = get_secret_store()
        db = Database(database or paths.database_path())
    inventory = InventoryService(db, secrets)
    redactor = Redactor()
    connections = ConnectionManager(inventory, factory or (demo_factory if demo else ssh_factory), on_password=redactor.add)
    state = AppState(db=db, secrets=secrets, inventory=inventory, connections=connections, redactor=redactor, demo=demo)
    if demo and not inventory.list():
        for title, host, region, tags in (
            ("demo-edge", "192.0.2.10", "NL", ["edge", "demo"]),
            ("demo-branch", "192.0.2.20", "DE", ["branch", "demo"]),
        ):
            inventory.create(RouterCreate(title=title, host=host, password="demo-password", region=region, tags=tags))
    return state
