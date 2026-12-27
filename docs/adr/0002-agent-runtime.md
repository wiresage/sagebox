# ADR 0002: Agent runtime

- Status: proposed for the PoC (2026-11-02), awaiting the maintainer's OK
- Related: [provider-auth.md](../provider-auth.md), [ADR 0003](0003-generative-ui-protocol.md)

## Context

The agent must work with GitHub Copilot, OpenAI and Anthropic behind one provider interface, use mikrotik-mcp as its tools, routeros-skills as its knowledge and routeros-lsp to check scripts, and never change a router without a person's approval. Two designs were asked for:

- (a) LangChain and LangGraph for OpenAI and Anthropic, plus the GitHub Copilot SDK for Copilot.
- (b) The GitHub Copilot SDK alone, using its bring-your-own-key (BYOK) mode for OpenAI and Anthropic keys.

## Decision

**(b), the Copilot SDK alone** (`github-copilot-sdk` 1.0.28, MIT, Python 3.11 or newer, generally available), behind two SageBox interfaces:

- `AgentRuntime` (start, chat as an event stream, stop), so the runtime can be swapped.
- `Provider` (id, label, auth kinds, models, a method that returns the SDK `provider` configuration or the GitHub token). Registered: `copilot`, `openai`, `anthropic` and a generic OpenAI-compatible entry (Ollama and similar).

Configuration rules:

1. `CopilotClient(mode="empty", ...)` with `available_tools` set to custom tools plus the `skill` built-in. No shell, file or web tool is ever offered to the model.
2. `use_logged_in_user=False`. SageBox passes an explicit token and never lets the runtime read credentials created by the `copilot` CLI or `gh`.
3. Router tools are proxied by SageBox (an MCP client talks to a read-only mikrotik-mcp child process) and exposed as custom tools. The MCP server is not attached to the runtime, so router passwords never enter the runtime process and every result passes SageBox redaction.
4. The client environment is `{**os.environ, "COPILOT_TELEMETRY_DISABLED": "true"}`, the runtime state directory is SageBox's own (`base_directory`), and the default "GitHub Copilot coding agent" system prompt is replaced.

## Why not (a)

- It means two agent loops. LangGraph would drive OpenAI and Anthropic, and the Copilot runtime would drive Copilot. Tool handling, permission gating, prompts, streaming and tests would exist twice, and the agent would behave differently per provider.
- The SDK already has what SageBox needs: `SKILL.md` skills, tools with per-tool permission, hooks, streaming events, session persistence and compaction, and a model-provider override. With LangGraph, SageBox would write the skill loader, the gating and the compaction.
- BYOK covers the providers asked for: OpenAI (chat completions or responses), Anthropic (Messages API), Azure and Foundry, and any OpenAI-compatible endpoint. Key authentication only.
- Weight: the SDK wheel is 0.9 MB. The LangChain stack (`langchain`, `langgraph`, `langchain-openai`, `langchain-anthropic`) brings many transitive packages into a frozen installer.

Other options rejected: an own loop on the `openai` and `anthropic` SDKs (more code than (a)), and the Claude Agent SDK (Anthropic only, and see [provider-auth.md](../provider-auth.md)).

## Spike results (2026-11-02, Windows 11, SDK 1.0.28, runtime 1.0.105)

Run against a local mock OpenAI server, so no key and no cost.

- `mode="empty"` with `available_tools = custom:* + builtin:skill` sent the model exactly two tools: `skill` and the custom one. Without `builtin:skill` only the custom tool. No shell, edit, view or web tool.
- A custom Python tool round-trips (the model's call reached the handler with the right arguments, the result went back, the model answered). `skip_permission=True` produced no permission request.
- Streaming and tool calls over the chat completions wire format work.
- Enabling `skill` puts the skill names into the system prompt. The default prompt still opens with "You are GitHub Copilot, an AI coding agent".
- `CopilotClient(env=...)` replaces the child environment. With only one variable set, the runtime failed on Windows with `os error 10106` (Winsock) until the full environment was passed.
- The runtime downloads on first use or with `python -m copilot download-runtime`: 153 MB on Windows, checked against a checksum file, cached in a configurable directory (`COPILOT_CLI_EXTRACT_DIR`, or `COPILOT_CLI_PATH` to point at a copy).

Open after the spike: a real provider call, the network destinations of the runtime during a chat, and macOS and Linux behavior. The first agent slice ran these checks; see "As built" at the end.

## Consequences

- The runtime is a GitHub-owned native binary. The SDK is MIT, but the runtime is built from a separate repository and the SDK documentation does not state its license. SageBox downloads it on first use through the SDK and does not redistribute it. Offline installs use `COPILOT_CLI_PATH`.
- Vendor concentration: if the SDK or its terms change, the `AgentRuntime` interface is the exit. A LangGraph implementation is the documented fallback.
- Prompt and tool design is shared by all providers, which makes quality comparable and testing simpler.
- A BYOK session needs an explicit model name. The model list comes from `on_list_models` or from SageBox's own provider calls.

## Revisit when

A spike result above fails on macOS or Linux, the runtime contacts hosts other than the chosen provider, or the SDK's BYOK mode loses a provider.

## As built (2026-11-04)

- **Network destinations.** With a proxy that refuses every connection, a BYOK chat attempted only the configured base URL (6 retries) and no other host, also during 3 seconds of idle. Telemetry is switched off with `COPILOT_TELEMETRY_DISABLED`. The first start downloads the runtime itself, about 150 MB.
- **A real provider call has not happened.** The runtime accepted the maintainer's `gh` login (an OAuth token) and the Copilot service refused it with HTTP 403, "not authorized to use this Copilot feature". It is not known whether that account has a Copilot plan or whether Copilot refuses this token type. Phase 3 in [roadmap.md](../roadmap.md) has the next step.
- **Saved sessions (2026-11-05).** The runtime saves every session under its home, in `session-state`, with the conversation text. SageBox names a session `<chat id>-<hash of the setup>`, resumes it after a restart, replaces it when the setup changed or it will not open, and deletes it with the chat. Tests with the real runtime and the mock model check the resume and the deletion.
- **macOS and Linux.** A chat with the Copilot runtime has not been tried there. CI runs the self-test of each installed copy, and nobody has run the installers on a real Mac or Linux desktop.

## Addendum, 2026-12-27: a second runtime for Claude plans

The Copilot SDK cannot use a Claude plan. The "Claude plan (through Claude Code)" provider runs the person's own `claude -p` for one turn at a time (`agent/claude_code.py`), behind the same `AgentRuntime` interface, and serves SageBox's tools to it over a loopback MCP server (`agent/mcp_http.py`). The rest of the app does not know which runtime answered. The terms question that stays open is in [../provider-auth.md](../provider-auth.md).
