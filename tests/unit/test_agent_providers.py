"""Providers and the provider settings: what each one needs, where keys go, what the API may show."""

from __future__ import annotations

import pytest

from sagebox.agent.config import AgentConfig, check_base_url
from sagebox.agent.providers import PROVIDERS, ProviderNotReady, ProviderSettings, get_provider
from sagebox.db import Database
from sagebox.secrets import MemorySecretStore


def test_the_registry_has_the_providers() -> None:
    assert list(PROVIDERS) == ["copilot", "openai", "anthropic", "claude-code", "compatible"]
    with pytest.raises(KeyError, match="Known providers"):
        get_provider("nope")


def test_every_provider_says_what_to_check_when_its_key_is_refused() -> None:
    for provider in PROVIDERS.values():
        assert provider.info.refusal_hint.endswith(".")
        assert "refusal_hint" not in provider.info.to_dict()  # it is said after a refusal, not shown on the settings screen


def test_copilot_needs_a_fine_grained_github_token() -> None:
    provider = get_provider("copilot")
    with pytest.raises(ProviderNotReady, match="GitHub token"):
        provider.session_provider(ProviderSettings(), None)
    with pytest.raises(ProviderNotReady, match="Classic"):
        provider.session_provider(ProviderSettings(), "ghp_classic")
    session = provider.session_provider(ProviderSettings(model="gpt-5"), "github_pat_abc")
    assert (session.model, session.github_token, session.provider) == ("gpt-5", "github_pat_abc", None)
    assert provider.session_provider(ProviderSettings(), "github_pat_abc").model is None  # the runtime picks its default


def test_openai_and_anthropic_are_bring_your_own_key() -> None:
    openai = get_provider("openai").session_provider(ProviderSettings(), "sk-test")
    assert openai.model == "gpt-5"
    assert openai.provider == {
        "type": "openai",
        "base_url": "https://api.openai.com/v1",
        "api_key": "sk-test",
        "wire_api": "responses",
    }
    anthropic = get_provider("anthropic").session_provider(ProviderSettings(model="claude-opus-5-5"), "sk-ant")
    assert anthropic.model == "claude-opus-5-5"
    assert anthropic.provider == {"type": "anthropic", "base_url": "https://api.anthropic.com", "api_key": "sk-ant"}
    for provider_id in ("openai", "anthropic"):
        with pytest.raises(ProviderNotReady, match="API key"):
            get_provider(provider_id).session_provider(ProviderSettings(), None)


def test_a_compatible_server_needs_an_address_and_a_model_but_not_a_key() -> None:
    provider = get_provider("compatible")
    with pytest.raises(ProviderNotReady, match="base URL"):
        provider.session_provider(ProviderSettings(), None)
    with pytest.raises(ProviderNotReady, match="model"):
        provider.session_provider(ProviderSettings(base_url="http://localhost:11434/v1"), None)
    session = provider.session_provider(ProviderSettings(model="llama3", base_url="http://localhost:11434/v1"), None)
    assert session.provider == {"type": "openai", "base_url": "http://localhost:11434/v1", "wire_api": "completions"}


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("http://localhost:11434/v1/", "http://localhost:11434/v1"),
        ("  https://llm.example.org  ", "https://llm.example.org"),
        ("", ""),
    ],
)
def test_base_urls_are_normalised(url: str, expected: str) -> None:
    assert check_base_url(url) == expected


@pytest.mark.parametrize("url", ["ftp://host/x", "localhost:11434", "http://", "https://user:pw@host/v1", "file:///etc/passwd"])
def test_bad_base_urls_are_refused(url: str) -> None:
    with pytest.raises(ValueError, match=r"(?i)address"):
        check_base_url(url)


def test_the_active_provider_defaults_to_copilot_and_can_change(db: Database, secret_store: MemorySecretStore) -> None:
    config = AgentConfig(db, secret_store)
    assert config.active() == "copilot"
    config.set_active("anthropic")
    assert AgentConfig(db, secret_store).active() == "anthropic"
    with pytest.raises(KeyError):
        config.set_active("nope")


def test_keys_go_to_the_keychain_and_never_into_status_or_the_database(db: Database, secret_store: MemorySecretStore) -> None:
    config = AgentConfig(db, secret_store)
    config.set_secret("openai", "  sk-very-secret  ")
    assert secret_store.get("provider:openai") == "sk-very-secret"
    status = config.status("openai")
    assert status["has_key"] is True
    assert status["ready"] is True
    assert "sk-very-secret" not in str(status)
    with db.connect() as conn:
        stored = " ".join(row["value"] for row in conn.execute("SELECT value FROM settings"))
    assert "sk-very-secret" not in stored
    config.clear_secret("openai")
    assert config.status("openai")["ready"] is False
    with pytest.raises(ValueError, match="empty"):
        config.set_secret("openai", "   ")


def test_only_a_compatible_server_takes_a_base_url(db: Database, secret_store: MemorySecretStore) -> None:
    config = AgentConfig(db, secret_store)
    config.save("openai", model="gpt-5-mini", base_url="http://attacker.example")
    assert config.settings("openai").base_url == ""
    assert config.settings("openai").model == "gpt-5-mini"
    config.save("compatible", model="llama3", base_url="http://localhost:11434/v1/")
    assert config.settings("compatible") == ProviderSettings(model="llama3", base_url="http://localhost:11434/v1")
    config.save("compatible", model="qwen")  # a partial update keeps the address
    assert config.settings("compatible").base_url == "http://localhost:11434/v1"
    status = config.status("compatible")
    assert status["ready"] is True and status["base_url"] == "http://localhost:11434/v1"


def test_a_provider_that_only_lacks_a_model_says_so(db: Database, secret_store: MemorySecretStore) -> None:
    """The model menu must work then, or a model could never be picked."""
    config = AgentConfig(db, secret_store)
    assert config.status("compatible")["needs_model"] is False  # no address yet
    config.save("compatible", base_url="http://localhost:11434/v1")
    status = config.status("compatible")
    assert status["ready"] is False and status["needs_model"] is True
    config.save("compatible", model="llama3")
    status = config.status("compatible")
    assert status["ready"] is True and status["needs_model"] is False
    assert config.status("openai")["needs_model"] is False  # no key: a model is not what is missing
