# ADR 0004: RouterOS transport

- Status: proposed for the PoC (2026-11-02), awaiting the maintainer's OK
- Related: [architecture, section 6](../architecture.md#6-routeros-access)

## Context

SageBox needs structured data for tables and dashboards, Safe Mode for changes, a terminal, file transfer for backups, and a way to manage many routers. The choices are the binary API (8728) or API-SSL (8729), the REST API (80 or 443) and SSH (22). mikrotik-mcp uses SSH with one fresh connection per command and parses text.

## Decision

**SSH for everything**, with structured reads answered as JSON by the router:

- **Read:** `:put [:serialize to=json options=json.no-string-conversion [<menu> print detail as-value]]` over an exec channel.
- **Write:** only through the change engine. The approved script is uploaded over SFTP and run with `/import` in an interactive console that has Safe Mode (Ctrl+X). `/import ... dry-run` lets the router check command and parameter names first.
- **Terminal:** an interactive channel with a PTY, bridged to xterm.js.
- **Files:** SFTP (backups and exports).
- **Discovery:** MNDP on UDP 5678.

The code is ported from mikrotik-mcp (`MikroTikSSHClient`, `SafeModeManager` and the `DeviceConfig` inventory model, same organization and licence) and improved: a persistent transport per router, host key pinning, JSON reads, no module-level global state. Importing the package was ruled out because both classes read process-wide configuration at import time and resolve devices through a global inventory built from environment variables, which does not fit an app whose inventory is in SQLite and the keychain.

## Evidence (local lab, two RouterOS CHR containers, 7.25 and 7.23.8)

| Check | Result |
|---|---|
| REST `GET /rest/system/resource` | 200, JSON, every value a string |
| REST latency after warm-up | median 19 ms (7.25) and 16 ms (7.23.8) for `/interface` |
| REST errors | JSON with `error`, `message` and `detail` (400 for a bad path, 401 for bad credentials) |
| REST `POST /rest/safe-mode` | 400 `no such command` |
| REST service state | `www` (plain HTTP) enabled, `www-ssl` disabled (needs a certificate) |
| SSH fresh connect | 0.39 s (one 2.1 s outlier on the other router) |
| SSH `:serialize` read | 35 to 85 ms, typed JSON (numbers, booleans, arrays) |
| `print as-value` against `print detail as-value` | the first returns a reduced property set (no `mtu`); the second returns all properties |
| `monitor-traffic <if> once as-value` | JSON with `rx-bits-per-second` and `tx-bits-per-second` for live charts |
| Safe Mode over an interactive SSH shell (mikrotik-mcp `SafeModeManager`) | enable 1.1 s, command 0.1 s, rollback 2.0 s |
| `/import file-name=x.rsc verbose=yes dry-run` | prints each statement with `#line N`, reports a bad command name or parameter with line and column and runs nothing; values are not checked (an unknown interface passes) |
| `/import file-name=x.rsc verbose=yes` inside Safe Mode | runs the statements, stops at the first error (`Script Error: ...` after the last `#line N`), and closing the session reverted the earlier statements |
| A chained sentinel (`cmd; :put "x"`) after a failing command | the sentinel never prints, because RouterOS drops the rest of the line. SageBox sends the sentinel as a second line |

## Why SSH

1. Safe Mode and the terminal need an interactive console. Only SSH (and telnet) provide one. The routeros-skills `routeros-fundamentals` skill says the same: SSH one-liners, the API, REST and MCP tools cannot use Safe Mode.
2. SFTP covers backups and exports.
3. One port, one credential and one trust mechanism (the host key), and SSH is enabled by default. REST is safe only with `www-ssl` and a certificate on every router, because plain `www` sends HTTP Basic credentials in the clear. API-SSL needs a certificate as well.
4. The reads are structured by the router, not by screen scraping.
5. Most of the client code already exists and is tested against this lab.

## Alternatives considered

| Option | Why not (for the PoC) |
|---|---|
| REST only | No Safe Mode, no terminal, certificate setup on every router |
| REST for reads and SSH for writes | Two credentials, two trust mechanisms, certificate provisioning. Kept as an optional later adapter behind the same `RouterSession` interface for routers where SSH is disabled |
| Binary API with `librouteros` | GPL-2.0-or-later, which does not fit an MIT project. Writing an own client is small but still has no Safe Mode |
| WinBox protocol (8291) | Proprietary and undocumented |

## Consequences

- RouterOS 7 releases that have `:serialize` (tested on 7.23.8 and 7.25). The connect probe checks and shows a clear message otherwise. A `print terse` parser is a possible fallback, not in the PoC.
- Each query is one SSH channel on a persistent transport. The channel and session limits of RouterOS are measured in the transport slice.
- Live data is polled (for example `monitor-traffic once` every second or two). Streaming commands are not used.
- Host keys are pinned on first use. mikrotik-mcp, which the agent's read tools run through, still accepts any key (`AutoAddPolicy`). Upstreaming a verification option is listed in the next steps.
- The router user needs the `ssh` and `read` policies for the views, `write` for changes and `ftp` for SFTP (mikrotik-mcp documents the `ftp` requirement). The transport slice checks what each feature really needs, and the settings page will list it.

## Revisit when

Routers with SSH disabled matter, RouterOS publishes a way to take Safe Mode over the API, or the channel limits turn out too low for several views polling at once.
