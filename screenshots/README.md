# Screenshots

How SageBox looks today, for design work. They are plain screens on purpose: the design is still the proof of concept's. Taken on 2026-11-07 from the source at the commit that added this folder, on Windows 11, dark theme, window size 1360 by 860.

What is real and what is not:

- The router is the RouterOS CHR lab (7.25.1) in Docker, reached over SSH. Two extra saved routers were made to show failures: one points at the WinBox port (8291), one has a wrong password.
- The assistant's answers come from a scripted local stand-in for a model, not from a real one. The wording is made up. The layout is real.
- In the answer screenshot the time and the copy and rewind buttons are shown. In the app they appear when the mouse is over a message.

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
| `14-assistant-answer.png` | A question and an answer, with the time and the copy and rewind buttons. |
| `15-assistant-message-menu.png` | The right-click menu on a message: Edit, Copy, Rewind from here. |

Real window screenshots can differ a little: the desktop window draws its own title bar.
