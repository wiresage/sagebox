# Settings

| Section | What is in it |
|---|---|
| Assistant | The provider, its key or sign-in, and for a Claude plan the Claude Code version and its update |
| Instructions | Your system prompts and pre-prompts, the shipped defaults, and SageBox's own rules, read only |
| Appearance | Theme |
| Safety | When an applied change reverts by itself, and whether script warnings block a change |
| Components | The version of mikrotik-mcp, routeros-skills and routeros-lsp in this copy |
| About | Version, system, where secrets are kept, mode and links |

## Where the component versions come from

`mikrotik-mcp` and `routeros-lsp` are Python packages: `uv.lock` pins them and [Dependabot](../../.github/dependabot.yml) proposes newer ones every month. `routeros-skills` is fetched at its newest commit when the app is built (`scripts/sync_skills.py`; `--commit` reproduces a build). The page reads what is installed.
