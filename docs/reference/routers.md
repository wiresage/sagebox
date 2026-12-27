# Routers

- Add routers, with the password in the OS keychain and the SSH host key pinned after you confirm its fingerprint. Find them on the network with MNDP discovery.
- Routers are reached over SSH, so use the SSH port, not the WinBox port.

## Dashboard

Identity, version, board and uptime, then the resources, refreshed while you look: CPU load (total and per core, with frequency), memory, disk, tracked connections against the maximum, traffic of all interfaces and of each one (with errors and drops), sensors, bad blocks and written sectors. A part a router does not have (a CHR has no sensors) is said or left out.

## Tables, menus and terminal

Tables for interfaces, IP addresses, routes, firewall rules, DHCP leases and logs, a menu browser for any RouterOS menu, and a terminal.

## Command palette

`Ctrl+K`. Suggestions are there before you type and narrow as you do. A first character picks what is searched:

| Start with | Searches |
|---|---|
| nothing | views, rows of this router, commands, RouterOS menus and settings |
| `>` | commands: theme, assistant panel, open a router |
| `/` | RouterOS menus and settings |
| `@` | rows of this router |

Arrow keys and Page Up or Down move, Enter opens, Esc closes. What you opened last is listed first.
