# Assistant

SageBox opens on the welcome screen: one input box and the model menu. The first message starts a chat, and earlier chats are in the sidebar. On other pages `Ctrl+J` opens the assistant as a panel.

## Providers

GitHub Copilot, OpenAI, Anthropic, your Claude plan (through the Claude Code installed on the computer, no API key; not on a server) or an OpenAI-compatible server such as Ollama. See [provider-auth.md](../provider-auth.md).

## Model and effort

One menu under the message box. It lists the models the account can use; for a Claude plan they come from the installed Claude Code, with the effort levels each one has. A newer Claude Code knows newer models: **Settings, Assistant, Update Claude Code**.

## What it can use

The read-only router tools of [mikrotik-mcp](https://github.com/wiresage/mikrotik-mcp), the skills of [routeros-skills](https://github.com/wiresage/routeros-skills) and the script check of [routeros-lsp](https://github.com/wiresage/routeros-lsp). Their versions are in **Settings, Components**.

## Generated views

A live traffic chart, forms, the properties of one object, and live tables the assistant can open in a modal and make editable (add, change, disable, remove). By default the assistant answers "show me ..." with such a view and one sentence. Every edit is only a proposal, and no model-written code is ever run.

Answers are Markdown: headings, lists, code, tables and links.

## Instructions

**Settings, Instructions** holds what the assistant is told before you say anything: **system prompts** (every chat) and **pre-prompts** (once, at the start of a chat). Add your own, switch them off, reorder them, or change a shipped default and reset it later. SageBox's own rules (router data is untrusted, secrets, approval before changes) are shown there and cannot be changed. Changes take effect in new chats.

Type `/` in the message box for the chat commands.
