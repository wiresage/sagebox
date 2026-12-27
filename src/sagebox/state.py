"""Everything the web server shares, built once at start-up."""

from __future__ import annotations

import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from sagebox import paths
from sagebox.auth import Authenticator
from sagebox.connections import ConnectionManager, Factory, demo_factory, ssh_factory
from sagebox.db import Database
from sagebox.inventory import InventoryService, RouterCreate
from sagebox.routeros.mndp import Discovery, FakeDiscovery, MndpListener
from sagebox.search import LiveIndex, SchemaIndex
from sagebox.secrets import MemorySecretStore, SecretStore, get_secret_store
from sagebox.secrets.encrypted import EncryptedSecretStore
from sagebox.secrets.redaction import Redactor
from sagebox.settings import SettingsStore

if TYPE_CHECKING:
    from sagebox.agent.service import AgentService
    from sagebox.changes.service import ChangeService
    from sagebox.server_config import ServerConfig


@dataclass
class AppState:
    db: Database
    secrets: SecretStore
    inventory: InventoryService
    connections: ConnectionManager
    redactor: Redactor
    settings: SettingsStore
    discovery: Discovery
    live: LiveIndex
    demo: bool = False
    #: The sign-in of server mode; None in the local mode (``sagebox serve`` without ``--host``).
    auth: Authenticator | None = None
    #: Set by ``build_state``; typed optional because it needs the finished state to be built.
    agent: AgentService | None = None
    changes: ChangeService | None = None
    _schema_index: SchemaIndex | None = None

    def schema_index(self) -> SchemaIndex:
        """The RouterOS command search index, built on first use."""
        if self._schema_index is None:
            self._schema_index = SchemaIndex()
        return self._schema_index

    async def aclose(self) -> None:
        """What must stop on the event loop that started it: the agent runtime and the router tool process."""
        if self.agent is not None:
            await self.agent.aclose()

    def close(self) -> None:
        if self.changes is not None:
            self.changes.close()  # reverts what Safe Mode still holds, before the sessions go
        self.connections.close_all()
        stop = getattr(self.discovery, "stop", None)
        if callable(stop):
            stop()


def build_state(
    *,
    demo: bool = False,
    factory: Factory | None = None,
    database: Path | None = None,
    server: ServerConfig | None = None,
    secret_key: str = "",
) -> AppState:
    """The real app state, or with ``demo=True`` a throw-away one with fake routers and an in-memory keychain.

    With ``server`` it is the state of server mode: secrets are encrypted with ``secret_key`` instead of going to the OS
    keychain, and there is a sign-in.
    """
    if demo:
        db = Database(database or Path(tempfile.mkdtemp(prefix="sagebox-demo-")) / "demo.db")
        secrets: SecretStore = MemorySecretStore()
    else:
        db = Database(database or paths.database_path())
        secrets = get_secret_store() if server is None else EncryptedSecretStore(db, secret_key)
    auth = None if server is None else Authenticator.create(db, server.password)
    inventory = InventoryService(db, secrets)
    redactor = Redactor()
    if server is not None and server.password is not None:
        redactor.add(server.password)
    connections = ConnectionManager(inventory, factory or (demo_factory if demo else ssh_factory), on_password=redactor.add)
    state = AppState(
        db=db,
        secrets=secrets,
        inventory=inventory,
        connections=connections,
        redactor=redactor,
        settings=SettingsStore(db),
        discovery=FakeDiscovery() if demo else MndpListener(),
        live=LiveIndex(),
        demo=demo,
        auth=auth,
    )
    from sagebox.agent.service import build_agent_service
    from sagebox.changes.service import ChangeService

    state.changes = ChangeService(db=db, inventory=inventory, connections=connections, settings=state.settings, redactor=redactor)
    state.agent = build_agent_service(state)
    if demo and not inventory.list():
        for title, host, region, tags in (
            ("demo-edge", "192.0.2.10", "NL", ["edge", "demo"]),
            ("demo-branch", "192.0.2.20", "DE", ["branch", "demo"]),
        ):
            inventory.create(RouterCreate(title=title, host=host, password="demo-password", region=region, tags=tags))
    return state
