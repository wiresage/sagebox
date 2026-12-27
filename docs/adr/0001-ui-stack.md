# ADR 0001: UI stack

> Superseded in part on 2026-12-27: the Qt window was removed and SageBox is a web app ([ADR 0006](0006-web-deployment.md)). The React front end stands.

- Status: proposed for the PoC (2026-11-02), awaiting the maintainer's OK
- Related: [ADR 0003](0003-generative-ui-protocol.md), ADR 0005

## Context

SageBox needs a desktop app for Windows, macOS and Linux with Python as the core language. The generative UI protocol (A2UI) has maintained renderers for the web (Lit, React, Angular) and Flutter, so the UI layer should be web technology. Only the Windows machine can be run by the developer; macOS and Linux are verified by CI. The visual design will change a lot after the PoC.

## Decision

1. **UI:** a React 19, Vite and TypeScript single-page app, built to static files. Hand-built views and the A2UI renderer (`@a2ui/react`, the official one) live in the same app.
2. **Backend:** FastAPI with uvicorn, bound to `127.0.0.1` on a random port. A per-launch token, `Host` and `Origin` checks and a strict CSP protect it. It serves the built UI and the API.
3. **Shell:** PySide6 with `QWebEngineView`. One window, a single-instance lock, no logic of its own. PySide6 is an optional extra (`sagebox[desktop]`), so tests and server-only runs do not install Qt.
4. **Headless mode:** `sagebox serve` runs the same server without Qt. The UI is developed in a browser, tested with Playwright, and verified in the Claude browser pane through it. `sagebox --self-test` starts the server and checks that the window content loads, for CI and for frozen builds.

## Alternatives considered

| Option | Why not |
|---|---|
| pywebview with the same web UI | Dependency is 0.5 MB and installers would be 30 to 50 MB, but it uses three different engines (WebView2, WKWebView, WebKitGTK). Linux needs system GTK and WebKit libraries or its Qt backend, which brings Qt back. Rendering on macOS and Linux could not be checked locally. Because the shell is thin, switching later costs about a hundred lines. This is the first thing to revisit if installer size matters |
| Flet | UI is written in Python on Flutter. A2UI's Flutter renderer cannot be used from Python-driven Flet without a Dart extension, so SageBox would write its own renderer. Needs the Flutter toolchain in CI and produces no installers |
| Angular or Lit instead of React | The Angular renderer exists (`@a2ui/angular` 0.14). The maintainer's other apps are pinned to Angular 20 because this machine's Node (22.14) is older than current Angular requires. Lit is the reference renderer, but tables, terminal and palette libraries are thinner. React has the official renderer and the widest ecosystem |
| Native Qt widgets | No A2UI renderer, most work, hardest to restyle |
| Electron or Tauri | Puts Node or Rust in the shell. The brief asks for Python as the core with a web layer where needed |

## Consequences

- One rendering engine (Chromium inside QtWebEngine) on all three systems, so a UI checked on Windows and in a browser behaves the same on the others.
- The UI is testable without a window, and the shell can be replaced without touching the product.
- Installers are large. The PySide6 wheels alone are 82 MB (Essentials) plus 41 MB (Addons) on Windows, 84 plus 59 MB on Linux and 116 plus 91 MB on macOS, before unpacking.
- Qt WebEngine's sandbox can fail in containers and on Ubuntu 24.04 runners (user namespaces are restricted). CI smoke tests set `QTWEBENGINE_DISABLE_SANDBOX=1`; the shipped app keeps the sandbox on.
- PySide6 is LGPL-3.0. The one-directory bundle keeps Qt as separate libraries, which satisfies the relink requirement.
- The local server is a new attack surface. The token, `Host` and `Origin` checks and CSP are part of the first backend slice, with tests.

## Revisit when

Installer size becomes a problem, or WebView2 and WKWebView prove adequate for the A2UI renderer and Linux packaging with pywebview turns out simple.
