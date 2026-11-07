"""The provider interface.

A provider says how SageBox signs in to a model service and how to describe it to the agent runtime. Adding a provider is one
module that builds a ``ProviderInfo`` and a ``session_config`` function, one line in ``registry.py`` and one test.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal, Protocol

AuthKind = Literal["api_key", "github_token", "none"]


@dataclass(frozen=True)
class ProviderInfo:
    id: str
    label: str
    auth: AuthKind
    default_model: str
    #: True when the user must give a base URL (a self-hosted OpenAI-compatible server).
    needs_base_url: bool = False
    default_base_url: str = ""
    #: Where the user gets a key or token, shown next to the key field.
    help_url: str = ""
    key_label: str = "API key"
    #: One or two plain sentences for the settings screen: what signing in means for this provider.
    note: str = ""
    #: What to check when the service refuses the key or token (HTTP 401 or 403). Said after the refusal; not part of ``to_dict``.
    refusal_hint: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "label": self.label,
            "auth": self.auth,
            "default_model": self.default_model,
            "needs_base_url": self.needs_base_url,
            "default_base_url": self.default_base_url,
            "help_url": self.help_url,
            "key_label": self.key_label,
            "note": self.note,
        }


@dataclass(frozen=True)
class ProviderSettings:
    """What the user chose for a provider. The secret is passed separately, straight from the keychain."""

    model: str = ""
    base_url: str = ""
    #: Reasoning effort the person chose in the chat box: "" (the model's own), low, medium, high, xhigh or max.
    effort: str = ""


@dataclass(frozen=True)
class SessionProvider:
    """What the runtime needs to start a model session."""

    #: ``None`` lets the runtime pick its default model.
    model: str | None
    #: The Copilot SDK ``provider`` dictionary for bring-your-own-key, or None for Copilot itself.
    provider: dict[str, Any] | None = None
    #: A GitHub token for Copilot sessions.
    github_token: str | None = None
    #: Reasoning effort, or None for the model's own.
    effort: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)


class Provider(Protocol):
    info: ProviderInfo

    def session_provider(self, settings: ProviderSettings, secret: str | None) -> SessionProvider:
        """Build the runtime configuration. Raises ``ProviderNotReady`` when a required key or setting is missing."""
        ...


class ProviderNotReady(ValueError):
    """The provider is missing a key, a token or a required setting. The message tells the user what to do."""
