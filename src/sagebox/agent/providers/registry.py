"""The provider registry. Adding a provider means one line here."""

from __future__ import annotations

from sagebox.agent.providers.base import Provider
from sagebox.agent.providers.builtin import (
    AnthropicProvider,
    ClaudeCodeProvider,
    CompatibleProvider,
    CopilotProvider,
    OpenAIProvider,
)

PROVIDERS: dict[str, Provider] = {
    p.info.id: p for p in (CopilotProvider(), OpenAIProvider(), AnthropicProvider(), ClaudeCodeProvider(), CompatibleProvider())
}


def get_provider(provider_id: str) -> Provider:
    try:
        return PROVIDERS[provider_id]
    except KeyError:
        raise KeyError(f"Unknown provider {provider_id!r}. Known providers: {', '.join(PROVIDERS)}.") from None
