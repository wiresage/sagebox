"""The providers SageBox ships: GitHub Copilot, OpenAI, Anthropic and any OpenAI-compatible server."""

from __future__ import annotations

from sagebox.agent.claude_code import find_cli
from sagebox.agent.providers.base import ProviderInfo, ProviderNotReady, ProviderSettings, SessionProvider

GITHUB_TOKEN_PREFIXES = ("github_pat_", "gho_", "ghu_")


class CopilotProvider:
    """GitHub Copilot through the Copilot SDK. The user's own GitHub token, never one found on the machine (docs/provider-auth.md)."""

    info = ProviderInfo(
        id="copilot",
        label="GitHub Copilot",
        auth="github_token",
        default_model="",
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
        return SessionProvider(model=settings.model or None, github_token=secret, effort=settings.effort or None)


class OpenAIProvider:
    info = ProviderInfo(
        id="openai",
        label="OpenAI",
        auth="api_key",
        default_model="gpt-5",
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
            effort=settings.effort or None,
        )


class AnthropicProvider:
    """Anthropic by API key only. Anthropic does not allow a third-party app to offer Claude.ai login (docs/provider-auth.md)."""

    info = ProviderInfo(
        id="anthropic",
        label="Anthropic",
        auth="api_key",
        default_model="claude-sonnet-5-5",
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
            effort=settings.effort or None,
        )


class ClaudeCodeProvider:
    """A Claude plan, through the person's own Claude Code. SageBox holds no credential (docs/provider-auth.md)."""

    info = ProviderInfo(
        id="claude-code",
        label="Claude plan (through Claude Code)",
        auth="none",
        default_model="sonnet",
        help_url="https://code.claude.com/docs/en/setup",
        note=(
            "Uses the Claude Code installed on this computer and the plan it is signed in with, so no API key is needed. "
            "Signing in happens on Anthropic's own page; SageBox never sees your password or token."
        ),
        refusal_hint="Sign in again with the button in Settings, and check that the plan includes the model.",
    )

    def session_provider(self, settings: ProviderSettings, secret: str | None) -> SessionProvider:
        if find_cli() is None:
            raise ProviderNotReady("Claude Code is not installed on this computer. Settings says where to get it.")
        return SessionProvider(
            model=settings.model or self.info.default_model, effort=settings.effort or None, extra={"runtime": "claude-code"}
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
            raise ProviderNotReady("Pick the model the server should use in the model menu of the assistant.")
        provider: dict[str, str] = {"type": "openai", "base_url": settings.base_url, "wire_api": "completions"}
        if secret:
            provider["api_key"] = secret
        return SessionProvider(model=settings.model, provider=provider, effort=settings.effort or None)
