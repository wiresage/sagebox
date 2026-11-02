"""Listing the models a key can use, to fill the model picker. Best effort: a failure only means the picker shows suggestions."""

from __future__ import annotations

import httpx

from sagebox.agent.providers.base import ProviderInfo, ProviderSettings

_TIMEOUT = 10.0


def list_models(info: ProviderInfo, settings: ProviderSettings, secret: str | None) -> list[str]:
    """Model ids for OpenAI, Anthropic and OpenAI-compatible servers. Raises ``httpx.HTTPError`` on a failed call."""
    base = (settings.base_url or info.default_base_url).rstrip("/")
    if info.id == "anthropic":
        response = httpx.get(
            f"{base}/v1/models",
            headers={"x-api-key": secret or "", "anthropic-version": "2023-06-01"},
            params={"limit": 100},
            timeout=_TIMEOUT,
        )
        response.raise_for_status()
        return sorted(str(m["id"]) for m in response.json().get("data", []))
    if info.id in ("openai", "compatible"):
        headers = {"Authorization": f"Bearer {secret}"} if secret else {}
        response = httpx.get(f"{base}/models", headers=headers, timeout=_TIMEOUT)
        response.raise_for_status()
        ids = [str(m["id"]) for m in response.json().get("data", [])]
        if info.id == "openai":
            # The list has embeddings, speech, image and moderation models too; keep the ones that chat.
            ids = [
                i
                for i in ids
                if i.startswith(("gpt-", "o1", "o3", "o4", "chatgpt-")) and "audio" not in i and "realtime" not in i
            ]
        return sorted(ids)
    return list(info.suggested_models)
