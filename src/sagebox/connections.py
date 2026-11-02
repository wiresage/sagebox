"""Open router sessions, one per saved router, created on first use."""

from __future__ import annotations

import threading
from collections.abc import Callable

from sagebox.inventory import InventoryService, Router
from sagebox.routeros.api import RouterAPI
from sagebox.routeros.errors import HostKeyMismatch
from sagebox.routeros.fake import FakeRouter
from sagebox.routeros.session import RouterSession
from sagebox.routeros.transport import Endpoint, fetch_host_key

Factory = Callable[[Router, str], RouterAPI]


def ssh_factory(router: Router, password: str) -> RouterAPI:
    return RouterSession(Endpoint(router.host, router.port, router.username, password, router.host_key_fingerprint))


def demo_factory(router: Router, password: str) -> RouterAPI:
    return FakeRouter(identity=router.title)


class ConnectionManager:
    def __init__(
        self,
        inventory: InventoryService,
        factory: Factory = ssh_factory,
        on_password: Callable[[str], None] | None = None,
    ) -> None:
        self._inventory = inventory
        self._factory = factory
        self._on_password = on_password
        self._sessions: dict[str, tuple[str | None, RouterAPI]] = {}
        self._locks: dict[str, threading.Lock] = {}
        self._guard = threading.Lock()

    def _lock_for(self, router_id: str) -> threading.Lock:
        with self._guard:
            return self._locks.setdefault(router_id, threading.Lock())

    def get(self, router_id: str) -> RouterAPI:
        """The connected session for a router. Raises the RouterOS errors (unknown host key, bad login, unreachable)."""
        router = self._inventory.get(router_id)
        with self._lock_for(router_id):
            cached = self._sessions.get(router_id)
            # A session built before the host key was pinned (or the address changed) must not be reused.
            if cached is not None and cached[0] == router.host_key_fingerprint:
                return cached[1]
            if cached is not None:
                cached[1].close()
                del self._sessions[router_id]
            password = self._inventory.password(router_id)
            if self._on_password is not None:
                self._on_password(password)  # so the redactor knows it before anything is read with it
            api = self._factory(router, password)
            api.connect()
            self._sessions[router_id] = (router.host_key_fingerprint, api)
            return api

    def close(self, router_id: str) -> None:
        with self._lock_for(router_id):
            cached = self._sessions.pop(router_id, None)
        if cached is not None:
            cached[1].close()

    def close_all(self) -> None:
        for router_id in list(self._sessions):
            self.close(router_id)

    def is_connected(self, router_id: str) -> bool:
        return router_id in self._sessions

    def trust(self, router_id: str, fingerprint: str) -> Router:
        """Pin the fingerprint the user confirmed, after checking that the router still presents exactly that key."""
        router = self._inventory.get(router_id)
        if self._factory is demo_factory:
            return router
        _, presented = fetch_host_key(router.host, router.port)
        if presented != fingerprint:
            raise HostKeyMismatch(router.host, router.port, fingerprint, presented)
        self.close(router_id)
        self._inventory.set_host_key(router_id, fingerprint)
        return self._inventory.get(router_id)
