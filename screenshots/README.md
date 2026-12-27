# Screenshots

How SageBox looks today, for design work. They are plain screens on purpose: the design is still the proof of concept's. Taken on 2026-11-07 from the source at the commit that added this folder, on Windows 11, dark theme, window size 1360 by 860.

What is real and what is not:

- The router is the RouterOS CHR lab (7.25.1) in Docker, reached over SSH. Two extra saved routers were made to show failures: one points at the WinBox port (8291), one has a wrong password.
- The assistant's answers come from a scripted local stand-in for a model, not from a real one. The wording is made up. The layout is real, and so is the table in the modal: it reads the lab router, and the proposal in 16 was checked by the router itself. It was never approved, so nothing was applied.
- In the screenshots with messages the time and the copy and rewind buttons are shown. In the app they appear when the mouse is over a message.

| File | What it shows |
|---|---|
| `01-routers.png` | The router list before anyone is logged in. |
| `02-login-failed-winbox-port.png` | A login that failed because the saved port is WinBox's, with the connection log. The left panel has no router menus: nobody is logged in. |
| `03-trust-the-ssh-key.png` | The first connection to a router asks to trust its SSH key. |
| `04-login-failed-wrong-password.png` | A rejected login, with the connection log. |
| `05-dashboard.png` | After a good login the router's menus appear on the left, with the dashboard. |
| `06-interfaces.png`, `07-firewall-filter.png`, `08-logs.png` | Three of the tables. |
| `09-settings-test-connection.png` | Settings, the assistant provider after "Test connection". A key can be tested before it is saved, and the models it can use are listed. |
| `10-settings-about.png` | The rest of Settings, with the About card and its links. |
| `11-assistant-empty.png` | The assistant panel. The model and the effort are chosen under the message box. |
| `12-assistant-commands.png` | Typing `/` lists the commands. |
| `13-assistant-usage.png` | The answer to `/usage`. |
| `14-assistant-modal-editable-table.png` | The assistant answered with a generated modal that holds a live table of the router's IP addresses. Rows can be changed, disabled or removed, and a row can be added. |
| `15-edit-a-row.png` | The form of one row, filled in from the router. |
| `16-the-change-waits-for-approval.png` | The change from that form is only a proposal: the exact commands, the checks, and the approve and reject buttons. |
| `17-assistant-message-menu.png` | The right-click menu on a message: Edit, Copy, Rewind from here. |
| `18-assistant-panel-wider.png` | The assistant panel dragged wider. It can be resized from its left edge. |
| `19-assistant-page.png` | The assistant on a page of its own, from the left menu: the chats on the left, the conversation wide. |
| `20-settings-claude-plan.png` | The Claude plan provider: no key field, only whether Claude Code is signed in (2026-12-27). |
| `21-add-router.png` | The Add router form after its layout fix (2026-12-27). |
| `22-dashboard-metrics.png` | The dashboard with its resource figures (2026-12-27). |
| `23-command-palette.png` | The command palette with its suggestions (2026-12-27). |
| `24-model-and-effort.png` | The model and effort menu (2026-12-27). |

Real window screenshots can differ a little: the desktop window draws its own title bar.

## The web app (2026-12-27)

Taken in Chrome from the Docker image in server mode, light theme, 1360 by 850, against lab routers A and B. The assistant's answers come from the repository's mock model, so their wording and choice of view are scripted; the tables in the modals read the lab, and the change in 34 really ran on router A inside Safe Mode and was reverted.

| File | What it shows |
|---|---|
| `25-sign-in.png` | The sign-in of a server. |
| `26-welcome-first-run.png` | The welcome screen before there is a model or a router, with links to set them up. |
| `27-claude-plan-not-available.png` | The Claude plan provider on a server: not available, and why. |
| `28-dashboard.png` | A lab router's dashboard after trusting its SSH key. |
| `29-welcome.png` | The welcome screen: one input box and the model picker. |
| `30-generated-modal.png` | "Show me the IP addresses": a modal with a live, editable table. |
| `31-markdown-table.png` | A Markdown table in an answer. |
| `32-details.png` | The properties of one object in the `Details` view. |
| `33-change-waits-for-approval.png` | A proposed change with its exact commands and checks. |
| `34-applied-in-safe-mode.png` | The approved change held by Safe Mode, with Keep and Revert. |
| `35-instructions.png` | Settings, Instructions: system prompts, pre-prompts and the locked built-in text. |
| `36-earlier-instructions.png` | A chat that started before a prompt changed says so. |
| `37-narrow-welcome.png`, `38-narrow-menu.png` | A narrow screen: the welcome screen and the sidebar as a drawer. |

