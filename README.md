<div align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="img/header-dark.svg">
    <source media="(prefers-color-scheme: light)" srcset="img/header-light.svg">
    <img alt="SageBox" src="img/header-light.svg" width="480">
  </picture>

  <p><b>Manage MikroTik RouterOS from your browser or desktop, with an AI assistant built in.</b></p>

[![Build Status](https://github.com/wiresage/sagebox/actions/workflows/ci.yml/badge.svg?branch=master)](https://github.com/wiresage/sagebox/actions/workflows/ci.yml)
[![Status](https://img.shields.io/badge/status-proof%20of%20concept-FF6B35?style=flat-square)](PROGRESS.md)
[![Platforms](https://img.shields.io/badge/platforms-Docker%20%7C%20Linux%20%7C%20Windows%20%7C%20macOS-007ACC?style=flat-square)](docs/getting-started/docker.md)
[![Python](https://img.shields.io/badge/python-3.11%2B-007ACC?style=flat-square&logo=python&logoColor=white)](pyproject.toml)
[![RouterOS](https://img.shields.io/badge/RouterOS-7-8B5CF6?style=flat-square&logo=mikrotik&logoColor=white)](https://help.mikrotik.com/)
[![MIT License](https://img.shields.io/badge/license-MIT-FF6B35?style=flat-square)](LICENSE)
[![Discord](https://img.shields.io/badge/Discord-Join%20us-5865F2?style=flat-square&logo=discord&logoColor=white)](https://discord.gg/kmVSpstbNU)

</div>

SageBox is a self-hosted web app (and a desktop app) for MikroTik RouterOS. It does what WinBox does for everyday work (connect to a router, look at it, change it) and adds an AI assistant that reads your routers, shows what you ask for on screen and proposes changes. Nothing reaches a router without the exact commands on screen, a script check, your approval, RouterOS Safe Mode and a history entry.

## Run it

Docker, for one owner on your own machine or home server ([full guide](docs/getting-started/docker.md)). The image is private like the repository, so `docker login ghcr.io` first.

```bash
mkdir -m 700 secrets
openssl rand -base64 18 > secrets/password
openssl rand -base64 32 > secrets/key
chmod 644 secrets/password secrets/key
docker compose up -d
```

Open <http://localhost:8765> and sign in with the password in `secrets/password`. For the desktop app see the [installation guide](docs/getting-started/installation.md).

## Demo Videos

A video is coming.

<!-- Attach the video here: drag the file into this file in the GitHub web editor and put the link on its own line. -->

### Screenshots

| | |
|---|---|
| ![The welcome screen](screenshots/29-welcome.png) | ![A generated view with a live table](screenshots/30-generated-modal.png) |
| ![A change held by Safe Mode](screenshots/34-applied-in-safe-mode.png) | ![The dashboard](screenshots/22-dashboard-metrics.png) |

## Documentation

📚 **[Full Documentation](docs/README.md)** - Guides, reference and design records

### Quick Links

- **[Docker Guide](docs/getting-started/docker.md)** - Run SageBox as a web app
- **[Installation Guide](docs/getting-started/installation.md)** - The desktop app
- **[Features](docs/reference/README.md)** - What works today, and what does not
- **[Development Guide](docs/getting-started/development.md)** - Build, run and test from source
- **[AI Providers](docs/provider-auth.md)** - Sign in to the assistant, and what the terms say
- **[Security](docs/security.md)** - What is protected, how, and what is not
- **[Architecture](docs/architecture.md)** - What it is made of and why
- **[Contributing Guide](CONTRIBUTING.md)** - Help improve SageBox

## Contributors ❤️

SageBox is built by the people below. Thank you for every commit, issue, review and idea.

<p>
<a href="https://github.com/jeff-nasseri" title="jeff-nasseri"><img src="https://avatars.githubusercontent.com/u/57312476?s=72" width="72" height="72" alt="jeff-nasseri" /></a>
</p>

Contributions of every kind are welcome: code, bug reports, documentation and reviews all move the project forward. Start with the [Contributing Guide](CONTRIBUTING.md).

## Community

Got a question, an idea, or something you'd like to talk through? Join us on [Discord](https://discord.gg/kmVSpstbNU). Users and contributors are both welcome.

## License

SageBox is licensed under the [MIT License](LICENSE). The bundled RouterOS reference pages are MikroTik's documentation and keep their own copyright (see the notice that the installers carry).

MikroTik, RouterOS and WinBox are trademarks of MikroTik. This project is not affiliated with or endorsed by MikroTik.
