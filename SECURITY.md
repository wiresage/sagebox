# Security Policy

## Overview

SageBox manages network equipment and talks to AI providers on the user's behalf, so it handles credentials and can change router configuration. The design goal is that a mistake or an attack on any one part (the model, a router's data, a web page, another local program) cannot silently change a router or leak a secret. The mechanisms are described in [docs/architecture.md](docs/architecture.md) (sections 7 to 10).

## Supported versions

SageBox is a proof of concept. Security fixes ship in the newest release only.

## Reporting a vulnerability

**Do not report a vulnerability in a public issue or pull request.**

While the repository is private, tell the maintainer directly (Jeff Nasseri, sir.jeff.nasseri@gmail.com) or use a private channel inside the `wiresage` organization. Once the repository is public, use GitHub's private vulnerability reporting: open the **Security** tab and choose **Report a vulnerability**.

Please include:

- what you found and what an attacker gains
- the SageBox version (`sagebox --version`) and your operating system
- steps to reproduce
- a suggested fix, if you have one

You can expect an acknowledgment within 7 days and a first assessment within 14 days. We aim to release a fix within 90 days and will credit you unless you prefer to stay anonymous.

## Scope

In scope:

- A way for the agent, a generated view or router-supplied text to change a router without the approval step
- Anything that sends a secret (router password, API key, token, pre-shared key) to a model, a log, the database or a file
- A way for another local program or a web page to use the local API (token, `Host` and `Origin` checks, CSP)
- Server mode: a way to reach the API or a WebSocket without the owner's session, to get past the login limit, or to read the sealed secrets without the key
- Command injection into a RouterOS command from model or user text
- A generated view that runs code, loads remote content or imitates the approval card
- Unsafe handling of SSH host keys or credentials

Out of scope: vulnerabilities in RouterOS itself (report those to MikroTik), the AI providers and their models, and the Copilot runtime (report to GitHub). Behavior of deployments that give the router account more rights than SageBox needs is documented, not a vulnerability.

## What the PoC does about it

- The model has no write tool. Changes go through a change request that a person approves; the approval is bound to the SHA-256 of the exact commands and applied inside RouterOS Safe Mode where possible.
- Secrets live only in the OS keychain. Data sent to a model is redacted first.
- The local server listens on 127.0.0.1 only, behind a per-launch token, with `Host` and `Origin` checks and a strict content security policy.
- Router SSH host keys are pinned on first use.
- Generated views use a fixed component catalog. No component accepts HTML, script or a URL.

## Known limitations

- mikrotik-mcp, which runs the agent's read tools, still accepts any SSH host key.
- Installers are not signed or notarized yet, so Windows SmartScreen and macOS Gatekeeper warn on first launch.
- The Copilot runtime is a native program downloaded from GitHub on first use. Its network behavior during a bring-your-own-key chat has not been audited yet.
