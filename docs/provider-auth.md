# Provider authentication

How SageBox signs in to each AI provider, what the providers' terms allow for a third-party desktop app, and what the PoC does. Checked on 2026-11-02; the Anthropic section again on 2026-12-27. Provider terms change, so each row says when to look again.

## Rules SageBox follows

1. API keys for every provider. Keys are stored only in the OS keychain and are never logged.
2. A subscription sign-in is offered only where the provider officially allows it for third-party apps.
3. SageBox never extracts, reuses or imitates the tokens of another client. It does not read the credential stores of the `copilot` CLI, `gh`, Claude Code or Codex. The Copilot SDK is configured with `use_logged_in_user=False`, so the runtime does not read them either. The user pastes or creates a token for SageBox itself.

## Summary

| Provider | API key | Subscription sign-in | PoC |
|---|---|---|---|
| GitHub Copilot | Not applicable (a GitHub token is the credential) | Yes, officially, through the Copilot SDK | Token pasted in Settings; "Sign in with GitHub" is the next step |
| OpenAI | Yes (BYOK) | Possible for open-source and locally hosted apps (preview); not for paid or hosted apps without OpenAI's approval | API key only; ChatGPT sign-in documented as a next step |
| Anthropic | Yes (BYOK) | No own claude.ai login. The person's own Claude Code can be used (see below) | API key, or the person's own Claude Code |

## GitHub Copilot

- The Copilot SDK (`github-copilot-sdk`, generally available) is the official way for an app to use a Copilot subscription. A subscription is required unless the session uses BYOK. There is a free tier with limited usage.
- Credentials the SDK accepts: the signed-in user of the `copilot` CLI (then `gh` credentials), a GitHub OAuth App or GitHub App user token, environment variables (`COPILOT_GITHUB_TOKEN`, `GH_TOKEN`, `GITHUB_TOKEN`), or BYOK. Token types: `gho_` (OAuth), `ghu_` (GitHub App user) and `github_pat_` (fine-grained personal access token) work; classic `ghp_` tokens do not.
- **PoC:** the user pastes a fine-grained token (or an OAuth token) in Settings. It goes to the keychain and to the SDK as `github_token`, with `use_logged_in_user=False`, so SageBox never picks up a token that another tool created.
- **Live check, 2026-11-04:** the runtime started and signed in with the OAuth token (`gho_`) that the maintainer's `gh` login had created, but the Copilot service answered the first request with HTTP 403, "unauthorized: not authorized to use this Copilot feature". So the sign-in path has not worked end to end yet. It is not known whether that account has a Copilot plan or whether Copilot refuses this token type. The permission named in the hint ("Copilot Requests" on a fine-grained token) comes from GitHub's documentation and is not confirmed live. Settings and the chat show the refusal in plain words with that hint.
- **Next step:** a "Sign in with GitHub" button using the OAuth device flow. It needs a GitHub OAuth App or GitHub App owned by the `wiresage` organization (Settings, Developer settings), which only an owner can create. The SDK documentation describes the flow and says token storage and refresh are the app's job.
- Sources: [authentication](https://github.com/github/copilot-sdk/blob/main/docs/auth/authenticate.md), [GitHub OAuth setup](https://github.com/github/copilot-sdk/blob/main/docs/setup/github-oauth.md), [BYOK](https://github.com/github/copilot-sdk/blob/main/docs/auth/byok.md).

## OpenAI

**API key.** Works through BYOK with `type: "openai"` and either the chat completions or the responses wire format. Usage is billed by OpenAI to the key owner.

**"Sign in with ChatGPT".** OpenAI describes three uses: sign-in on a website, sign-in in a ChatGPT plugin, and ChatGPT plan usage for open-source and locally hosted apps.

- Website and plugin sign-in are limited to a select group of commercial partners for now. Access is by an interest form (waitlist).
- For open-source and locally hosted apps the documentation describes a direct flow with no client secret and no partner key. It is an OAuth authorization-code flow with PKCE in the browser and a loopback redirect on `127.0.0.1` (not `localhost`). A first sign-in registers the install with `client_id=dynamic_agent_client` and OpenAI returns a per-install client id. Scopes include `chatgpt.tokens.use.direct`, and the resource is `https://api.openai.com/v1`. The access token is used as a bearer credential for `POST /v1/responses` on the public API with `store: false` and `stream: true` on every request, and `GET /v1/models` lists the models. It must not be pointed at ChatGPT's internal `backend-api`. Plan limits surface as stream errors. A valid ID token alone does not authorize plan usage.
- The same page sends anyone who wants to offer plan usage in a paid or remotely hosted app to the interest form instead.
- The DevKit (`openai/sign-in-with-chatgpt-devkit`) is under the "Sign-in with ChatGPT DevKit Noncommercial License v1.0". SageBox must not copy DevKit code. It would implement the documented flow itself.

**Is it open to SageBox?** On paper yes: SageBox is a locally hosted desktop app and the WireSage organization publishes open source. Three things stand in the way today: the repository is private, which is not "open-source" in practice; any paid or hosted offering would need OpenAI's approval; and the program is described as a preview (a "Preview limitations" page exists that could not be read). **PoC decision:** not implemented. Revisit when the repository is public. The implementation plan is a `chatgpt` provider (loopback OAuth, tokens in the keychain, handed to the Copilot SDK with `bearer_token_provider`, `base_url` `https://api.openai.com/v1` and `wire_api` `responses`). Whether the Copilot runtime sends `store: false` and `stream: true` as required is the open technical question.

Sources: [overview](https://developers.openai.com/siwc), [request a client ID](https://developers.openai.com/siwc/request-client-id), [open-source and local apps](https://developers.openai.com/siwc/token-sharing-open-source), [sign-in](https://developers.openai.com/siwc/token-sharing-open-source/sign-in), [models and inference](https://developers.openai.com/siwc/token-sharing-open-source/models-and-inference), [DevKit](https://github.com/openai/sign-in-with-chatgpt-devkit).

## Anthropic

Two ways, listed as two providers.

**API key (BYOK)** with `type: "anthropic"` and `https://api.anthropic.com`, key in the keychain. This is what Anthropic tells developers to use. Amazon Bedrock, Google Cloud and Microsoft Foundry credentials are the supported alternatives for later.

**Claude plan (through Claude Code)**, added 2026-12-27. SageBox runs the unmodified `claude` program the person installed, one `claude -p` process per chat turn, and the turn counts against the plan that program is signed in with.

- What the terms say (checked 2026-12-27): third-party developers may not offer claude.ai login in their apps, route requests through plan credentials on behalf of users, or collect, store or intermediate credentials or session tokens. The same page says none of this prevents an end user from signing in to the unmodified Claude Code binary with their own subscription, including where a platform hosts it, if the binary is unmodified, its sign-in methods are left alone and each user authenticates for themselves. Sources: [legal and compliance](https://code.claude.com/docs/en/legal-and-compliance), [Agent SDK overview](https://code.claude.com/docs/en/agent-sdk/overview).
- What SageBox does to stay inside that: no login screen of its own (the Settings button runs `claude auth login`, which opens Anthropic's page), no `setup-token` field, no reading of `~/.claude` credentials, no change to the binary. It reads only `claude auth status` to say whether there is a sign-in and which plan.
- **What is not settled.** The Agent SDK page also says Anthropic does not allow third-party developers to offer "claude.ai login or rate limits for their products" without approval, and no page says whether an app that drives the person's own CLI counts as that. Treat this provider as fine for the owner's own use of this private PoC and **ask Anthropic before SageBox is distributed to other people**, or remove the provider from that build.
- **On a SageBox server this provider is not available** (2026-12-27): the image ships no `claude` and no sign-in, the settings say why, and the server refuses a turn. Whether an app may drive a person's CLI on a server they host is not settled either.
- How the turn is fenced in: built-in tools off (`--tools ToolSearch`), only `mcp__sagebox__*` allowed with `--permission-mode dontAsk`, no user or project settings, hooks, plugins or MCP servers (`--setting-sources ""`, `--strict-mcp-config`), nothing saved to disk (`--no-session-persistence`, so earlier messages go along as text), and `ANTHROPIC_API_KEY`, `ANTHROPIC_AUTH_TOKEN` and `ANTHROPIC_BASE_URL` removed from its environment so it cannot silently bill a key. Router tools reach it through a loopback MCP server with a fresh token per turn (`agent/mcp_http.py`).
- Checked live on 2026-12-27 with Claude Code 2.1.341 and a Pro plan: sign-in status, a tool call, a deferred tool. The sign-in button was not tried (the machine was already signed in).

## Other endpoints

OpenAI-compatible servers (Ollama, vLLM, LiteLLM, Foundry Local) work through BYOK with a base URL and, if the server wants one, a key. SageBox offers one generic entry for them.

## When to look again

| What | When |
|---|---|
| Anthropic terms, OpenAI sign-in program status, Copilot SDK auth options | Before every release, and when a provider announces a change |
| Whether the Copilot runtime contacts only the chosen provider during a BYOK chat | In the agent slice, and after every SDK upgrade |
