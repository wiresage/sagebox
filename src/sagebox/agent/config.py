"""Which provider the agent uses and how each one is set up.

The choices (active provider, model, base URL) live in the ``settings`` table. API keys and tokens live only in the OS keychain, under
``provider:<id>``, and are never returned by anything in this module except ``secret`` for the runtime.
"""

from __future__ import annotations

import contextlib
import json
from collections.abc import Mapping
from dataclasses import replace
from typing import Any
from urllib.parse import urlsplit

from sagebox.agent.providers import PROVIDERS, ProviderNotReady, ProviderSettings, SessionProvider, get_provider
from sagebox.db import Database
from sagebox.secrets import SecretStore
from sagebox.secrets.keychain import provider_key_name

DEFAULT_PROVIDER = "copilot"
_ACTIVE_KEY = "agent.provider"
#: What the effort menu in the chat box offers. Empty means the model's own default.
EFFORTS = ("", "low", "medium", "high", "xhigh", "max")


def _choice_key(provider_id: str) -> str:
    return f"agent.provider.{provider_id}"


def check_base_url(url: str) -> str:
    """A server address with an http or https scheme and no credentials in it. Returns it without a trailing slash."""
    url = url.strip().rstrip("/")
    if not url:
        return ""
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise ValueError("The server address must start with http:// or https:// and name a host.")
    if parts.username or parts.password:
        raise ValueError("Do not put a user name or password in the server address. Use the API key field.")
    return url


class AgentConfig:
    def __init__(self, db: Database, secrets: SecretStore, unavailable: Mapping[str, str] | None = None) -> None:
        self._db = db
        self._secrets = secrets
        #: Providers this kind of installation cannot offer, with the reason to show (the Claude plan on a server).
        self._unavailable = dict(unavailable or {})

    def unavailable(self, provider_id: str) -> str | None:
        return self._unavailable.get(provider_id)

    def session_provider(self, provider_id: str, settings: ProviderSettings, secret: str | None) -> SessionProvider:
        """What the runtime needs for a turn. Raises ``ProviderNotReady`` with what is missing."""
        reason = self.unavailable(provider_id)
        if reason:
            raise ProviderNotReady(reason)
        return get_provider(provider_id).session_provider(settings, secret)

    # What the user chose ---------------------------------------------------------------------------------------------

    def active(self) -> str:
        value = self._read(_ACTIVE_KEY)
        return value if isinstance(value, str) and value in PROVIDERS else DEFAULT_PROVIDER

    def set_active(self, provider_id: str) -> None:
        get_provider(provider_id)
        self._write(_ACTIVE_KEY, provider_id)

    def settings(self, provider_id: str) -> ProviderSettings:
        raw = self._read(_choice_key(provider_id))
        if not isinstance(raw, dict):
            return ProviderSettings()
        return ProviderSettings(
            model=str(raw.get("model", "")), base_url=str(raw.get("base_url", "")), effort=str(raw.get("effort", ""))
        )

    def save(
        self, provider_id: str, *, model: str | None = None, base_url: str | None = None, effort: str | None = None
    ) -> ProviderSettings:
        """Change the model, address or effort of a provider; ``None`` keeps the saved value. Only providers that need an address take one."""
        provider = get_provider(provider_id)
        current = self.settings(provider_id)
        new_url = current.base_url
        if base_url is not None and provider.info.needs_base_url:
            new_url = check_base_url(base_url)
        if effort is not None and effort not in EFFORTS:
            raise ValueError(f"The effort must be one of: {', '.join(e or 'empty' for e in EFFORTS)}.")
        saved = ProviderSettings(
            model=(current.model if model is None else model.strip()),
            base_url=new_url,
            effort=(current.effort if effort is None else effort),
        )
        self._write(_choice_key(provider_id), {"model": saved.model, "base_url": saved.base_url, "effort": saved.effort})
        return saved

    # Secrets ---------------------------------------------------------------------------------------------------------

    def secret(self, provider_id: str) -> str | None:
        get_provider(provider_id)
        return self._secrets.get(provider_key_name(provider_id))

    def set_secret(self, provider_id: str, value: str) -> None:
        get_provider(provider_id)
        value = value.strip()
        if not value:
            raise ValueError("The key is empty.")
        self._secrets.set(provider_key_name(provider_id), value)

    def clear_secret(self, provider_id: str) -> None:
        get_provider(provider_id)
        self._secrets.delete(provider_key_name(provider_id))

    # For the API -----------------------------------------------------------------------------------------------------

    def status(self, provider_id: str) -> dict[str, Any]:
        """Everything the settings screen shows about one provider. Never the key."""
        provider = get_provider(provider_id)
        chosen = self.settings(provider_id)
        has_key = bool(self.secret(provider_id))
        secret = self.secret(provider_id)
        try:
            self.session_provider(provider_id, chosen, secret)
            problem = None
        except ProviderNotReady as exc:
            problem = str(exc)
        needs_model = False
        if problem and not chosen.model:
            with contextlib.suppress(ProviderNotReady):
                self.session_provider(provider_id, replace(chosen, model="any"), secret)
                needs_model = True
        return {
            **provider.info.to_dict(),
            "available": self.unavailable(provider_id) is None,
            #: Everything is set up but the model, so the model menu has to work although the provider is not ready.
            "needs_model": needs_model,
            "model": chosen.model,
            "effort": chosen.effort,
            "base_url": chosen.base_url or ("" if provider.info.needs_base_url else provider.info.default_base_url),
            "has_key": has_key,
            "ready": problem is None,
            "problem": problem,
        }

    # Storage ---------------------------------------------------------------------------------------------------------

    def _read(self, key: str) -> Any:
        with self._db.connect() as conn:
            row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
        if row is None:
            return None
        try:
            return json.loads(row["value"])
        except json.JSONDecodeError:
            return None

    def _write(self, key: str, value: Any) -> None:
        with self._db.transaction() as conn:
            conn.execute(
                "INSERT INTO settings (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, json.dumps(value)),
            )
