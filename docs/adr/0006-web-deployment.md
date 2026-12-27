# ADR 0006: SageBox as a self-hosted web app

- Status: built on 2026-12-27
- Related: [ADR 0001](0001-ui-stack.md), [ADR 0002](0002-agent-runtime.md)

## Context

SageBox was a desktop app: a Python server on loopback, a React UI and a Qt window around them. The maintainer wants to run it with `docker compose up` and open it in a browser, as the main product, while the desktop app and `sagebox serve` keep working. The scope is one owner on their own machine or home server, not a hosted service. The server stays in Python.

## Decision

1. **One server, two modes.** `sagebox serve --host <address>` is server mode; without `--host` nothing changes (loopback, one-time token). Both run the same app and the same routes; only the security middleware and the secret store differ. The mode is explicit, never guessed from the environment.
2. **One password, sessions in memory.** The password is `admin` until the owner changes it (the maintainer's decision, 2026-12-27): a mounted file wins, then the scrypt hash `sagebox set-password` saved (N=2^15, r=8, p=3). Sessions are random tokens kept hashed in memory: 12 hours idle, 7 days at most, gone after a restart. Logins are limited per address and in total. There are no users or roles; the `users` table and the sessions carry a user id so that adding people later adds rows, not a new design.
3. **The cookie needs HTTPS.** It is Secure, HttpOnly and SameSite=Strict. Browsers accept that on `localhost` without TLS, so the default works; any other `http://` public address is refused at start. Other devices go through the optional Caddy profile.
4. **Secrets are sealed in the database.** A container has no keychain. `EncryptedSecretStore` implements the same interface with AES-256-GCM, each value bound to its name, the key derived from a file or environment variable that is not allowed to live in the data folder. A wrong key is noticed at start.
5. **What needs a person's computer is off.** The Claude plan provider needs a Claude Code sign-in on a person's computer, and its terms for offering it to others are not settled ([provider-auth.md](../provider-auth.md)): the image ships no `claude` and the provider says why it is not available. MNDP discovery needs host networking.
6. **The image.** Multi-stage, pinned bases: Node builds the UI, uv installs SageBox with the UI and the RouterOS skills, the final stage is `python:3.12-slim` with that environment only, run by uid 10001 with a healthcheck. The compose file makes the root filesystem read-only and drops all capabilities. The Copilot runtime is not in the image: it is downloaded on first use into the data volume, so SageBox does not redistribute it.
7. **Publishing.** GitHub Actions pushes amd64 and arm64 images to `ghcr.io/wiresage/sagebox`, then starts what it published and signs in. The compose file is not published as a package: it is one file in the repository.

## Alternatives considered

| Option | Why not |
|---|---|
| A rewrite of the server in TypeScript | Everything that does real work (SSH, the change engine, the agent, redaction) is Python and tested. The brief asked to keep it |
| Server mode picked automatically when binding a non-loopback address | A surprise change of how one signs in. An explicit flag is clearer |
| A first-run setup page in the browser | Whoever reaches the server first would choose the password. The mounted file and `set-password` have no such window |
| Sessions in the database | A restart signing out is acceptable for one owner, and nothing about sessions is then ever on disk |
| JWT or signed cookies | Cannot be revoked without server state, which is what sessions are |
| Basic authentication in the reverse proxy | The app would not know who is asking, WebSockets and logout are awkward, and the protection would be lost without the proxy |
| Secrets as plain files in the volume | Anyone with the volume or a backup of it would have the router passwords |

## Consequences

- Later the same day the maintainer removed the desktop window and the installers: the web app is the only product, and `sagebox serve` stays for running from source.
- Backups need the data volume and the key, kept apart.
- A restart or an update signs the owner out.
- Behind the proxy, or through Docker's port publishing, all clients share one address for the login limit, so enough wrong tries from anywhere pause sign-in for up to 15 minutes. That errs on the safe side for a single owner.
