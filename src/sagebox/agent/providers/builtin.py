"""The providers SageBox ships: GitHub Copilot, OpenAI, Anthropic and any OpenAI-compatible server."""

from __future__ import annotations

from sagebox.agent.providers.base import ProviderInfo, ProviderNotReady, ProviderSettings, SessionProvider

GITHUB_TOKEN_PREFIXES = ("github_pat_", "gho_", "ghu_")


class CopilotProvider:
    """GitHub Copilot through the Copilot SDK. The user's own GitHub token, never one found on the machine (docs/provider-auth.md)."""

    info = ProviderInfo(
        id="copilot",
        label="GitHub Copilot",
        auth="github_token",
        default_model="",
        suggested_models=("gpt-5", "claude-sonnet-4.5"),
        help_url="https://github.com/settings/personal-access-tokens/new",
        key_label="GitHub token (github_pat_...)",
        note=(
            "Signs in with your own GitHub token through the Copilot SDK. It needs a fine-grained token and a Copilot "
            "subscription. SageBox never reads the token of the GitHub CLI or of an editor."
        ),
        refusal_hint=(
            "The account needs a Copilot plan, and the token must be allowed to use it: a fine-grained token with the "
            "Copilot Requests permission."
        ),
    )

    def session_provider(self, settings: ProviderSettings, secret: str | None) -> SessionProvider:
        if not secret:
            raise ProviderNotReady(
                "Add a GitHub token in Settings to use GitHub Copilot. It needs an active Copilot subscription."
            )
        if secret.startswith("ghp_"):
            raise ProviderNotReady(
                "Classic personal access tokens (ghp_) do not work with the Copilot SDK. Use a fine-grained token (github_pat_)."
            )
        return SessionProvider(model=settings.model or None, github_token=secret)


class OpenAIProvider:
    info = ProviderInfo(
        id="openai",
        label="OpenAI",
        auth="api_key",
        default_model="gpt-5",
        suggested_models=("gpt-5", "gpt-5-mini", "gpt-4.1"),
        default_base_url="https://api.openai.com/v1",
        help_url="https://platform.openai.com/api-keys",
        note="Uses an API key. Signing in with a ChatGPT account is not offered yet; docs/provider-auth.md says why.",
        refusal_hint="Check that the API key is valid, that its project may use the model, and that the account has credit.",
    )

    def session_provider(self, settings: ProviderSettings, secret: str | None) -> SessionProvider:
        if not secret:
            raise ProviderNotReady("Add an OpenAI API key in Settings.")
        return SessionProvider(
            model=settings.model or self.info.default_model,
            provider={
                "type": "openai",
                "base_url": settings.base_url or self.info.default_base_url,
                "api_key": secret,
                "wire_api": "responses",
            },
        )


class AnthropicProvider:
    """Anthropic by API key only. Anthropic does not allow a third-party app to offer Claude.ai login (docs/provider-auth.md)."""

    info = ProviderInfo(
        id="anthropic",
        label="Anthropic",
        auth="api_key",
        default_model="claude-sonnet-5-5",
        suggested_models=("claude-sonnet-5-5", "claude-opus-5-5", "claude-haiku-5-5"),
        default_base_url="https://api.anthropic.com",
        help_url="https://console.anthropic.com/settings/keys",
        note="Uses an API key. Anthropic does not allow other apps to offer Claude.ai sign-in.",
        refusal_hint="Check that the API key is valid and that the account has credit.",
    )

    def session_provider(self, settings: ProviderSettings, secret: str | None) -> SessionProvider:
        if not secret:
            raise ProviderNotReady("Add an Anthropic API key in Settings.")
        return SessionProvider(
            model=settings.model or self.info.default_model,
            provider={"type": "anthropic", "base_url": settings.base_url or self.info.default_base_url, "api_key": secret},
        )


class CompatibleProvider:
    """Ollama, vLLM, LiteLLM, Foundry Local and other servers that speak the OpenAI chat completions protocol."""

    info = ProviderInfo(
        id="compatible",
        label="OpenAI-compatible server",
        auth="api_key",
        default_model="",
        needs_base_url=True,
        default_base_url="http://localhost:11434/v1",
        help_url="https://github.com/ollama/ollama/blob/main/docs/openai.md",
        key_label="API key (optional)",
        note="For Ollama, vLLM, LiteLLM and other servers that speak the OpenAI chat completions protocol. Your prompts go to that server.",
        refusal_hint="Check the API key field and that the server accepts that key.",
    )

    def session_provider(self, settings: ProviderSettings, secret: str | None) -> SessionProvider:
        if not settings.base_url:
            raise ProviderNotReady(
                "Give the base URL of the server in Settings, for example http://localhost:11434/v1 for Ollama."
            )
        if not settings.model:
            raise ProviderNotReady("Give the model name the server should use in Settings.")
        provider: dict[str, str] = {"type": "openai", "base_url": settings.base_url, "wire_api": "completions"}
        if secret:
            provider["api_key"] = secret
        return SessionProvider(model=settings.model, provider=provider)
