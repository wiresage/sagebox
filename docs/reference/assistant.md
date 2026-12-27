# Assistant

`Ctrl+J` opens the panel; the Assistant page shows the same chats in full.

## Providers

GitHub Copilot, OpenAI, Anthropic, your Claude plan (through the Claude Code installed on the computer, no API key) or an OpenAI-compatible server such as Ollama. See [provider-auth.md](../provider-auth.md).

## Model and effort

One menu under the message box. It lists the models the account can use; for a Claude plan they come from the installed Claude Code, with the effort levels each one has. A newer Claude Code knows newer models: **Settings, Assistant, Update Claude Code**.

## What it can use

The read-only router tools of [mikrotik-mcp](https://github.com/wiresage/mikrotik-mcp), the skills of [routeros-skills](https://github.com/wiresage/routeros-skills) and the script check of [routeros-lsp](https://github.com/wiresage/routeros-lsp). Their versions are in **Settings, Components**.

## Generated views

A live traffic chart, forms, and live tables the assistant can open in a modal and make editable (add, change, disable, remove). Every edit is only a proposal, and no model-written code is ever run.

Type `/` in the message box for the chat commands.
