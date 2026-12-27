# SageBox in Docker

SageBox as a web app that you open in a browser: one owner, on your own machine or home server. For the desktop app see [installation.md](installation.md).

The image is `ghcr.io/wiresage/sagebox` (amd64 and arm64) and the compose file is published next to it as `ghcr.io/wiresage/sagebox-compose`. Both packages are private, like the repository: sign in first with a GitHub token that has `read:packages`.

```bash
docker login ghcr.io -u <your GitHub user>
```

## Start it

Make two secrets in a folder only you can open. The first is the password you sign in with (12 characters or more, your own or a random one); the second encrypts the saved router passwords and API keys.

```bash
mkdir -m 700 secrets
openssl rand -base64 18 > secrets/password
openssl rand -base64 32 > secrets/key
chmod 644 secrets/password secrets/key
```

The files are readable so that the container's user (id 10001) can read them; the folder's permission keeps other users of the machine out.

From a checkout of the repository:

```bash
docker compose up -d
```

Or without a checkout, from the published compose file (give the folder as an absolute path):

```bash
SAGEBOX_SECRETS_DIR="$PWD/secrets" docker compose -f oci://ghcr.io/wiresage/sagebox-compose:latest up -d
```

Compose shows the settings it will use and asks to go on; `-y` answers for you. Open <http://localhost:8765> and sign in with the password.

Then set up the assistant under Settings, Assistant, and add your routers under Routers. The first chat with the GitHub Copilot runtime, which also serves OpenAI, Anthropic and compatible servers, downloads it from GitHub (about 160 MB, kept in the data volume), so the container needs internet access once. The Claude plan provider is not available on a server ([provider-auth.md](../provider-auth.md)).

To use a branch before it is merged, add `SAGEBOX_VERSION=feat-web-app` (or take the compose artifact with that tag).

## Settings

Put them in `.env` next to the compose file ([.env.example](../../.env.example) has them all) or in the environment.

| Variable | Default | What it does |
|---|---|---|
| `SAGEBOX_VERSION` | `latest` | The image tag |
| `SAGEBOX_PORT` | `8765` | The port on this computer |
| `SAGEBOX_BIND` | `127.0.0.1` | The address the port is published on |
| `SAGEBOX_SECRETS_DIR` | `./secrets` | The folder with the files `password` and `key` |
| `SAGEBOX_PUBLIC_URL` | `http://localhost:<port>` | The address you open. Anything but `localhost` must be `https://` |
| `SAGEBOX_ALLOWED_HOSTS` | empty | More names the browser may use, comma separated (HTTPS only) |
| `SAGEBOX_DOMAIN`, `SAGEBOX_TLS` | `localhost`, `tls internal` | The HTTPS proxy, below |

Inside the container SageBox also reads `SAGEBOX_PASSWORD_FILE` and `SAGEBOX_SECRET_KEY_FILE` (or `SAGEBOX_SECRET_KEY`) and `SAGEBOX_DATA_DIR` (`/data`). The compose file sets them.

## From other devices: HTTPS

The login cookie is only sent over HTTPS, so another device needs the reverse proxy. In `.env`:

```bash
SAGEBOX_DOMAIN=sagebox.home.lan
SAGEBOX_PUBLIC_URL=https://sagebox.home.lan
```

```bash
docker compose --profile https up -d
```

`sagebox.home.lan` must resolve to the machine on the other devices. By default Caddy makes the certificate with its own authority: copy its root certificate out once and trust it on each device.

```bash
docker compose cp caddy:/data/caddy/pki/authorities/local/root.crt ./sagebox-root.crt
```

For a public name that reaches this machine on ports 80 and 443, set `SAGEBOX_TLS=` (empty) and Caddy gets a Let's Encrypt certificate. Think twice before putting a router manager on the internet: a VPN into your network is safer.

## Router discovery

MikroTik Neighbor Discovery (UDP 5678) is broadcast and does not reach a container's own network. On Linux, give SageBox the host's network:

```bash
docker compose -f docker-compose.yml -f docker-compose.hostnet.yml up -d
```

SageBox then listens on `127.0.0.1:8765` only. Without this, everything else works: add routers by their address.

## Passwords, keys and backups

- **Change the password:** write the new one into `secrets/password`, then `docker compose restart sagebox`. Restarting also signs out every session.
- **The key** must stay the one SageBox was set up with. With another key it refuses to start. If it is lost, delete the data volume and add the routers again.
- **Back up** the data volume and the `secrets` folder, and keep the two apart: together they are your router passwords.

```bash
docker compose stop sagebox
docker run --rm -v sagebox_data:/data:ro -v "$PWD":/backup alpine tar czf /backup/sagebox-data.tar.gz -C /data .
docker compose start sagebox
```

## Update

```bash
docker compose pull
docker compose up -d
```

## Without compose

```bash
docker run -d --name sagebox --restart unless-stopped -p 127.0.0.1:8765:8765 \
  -v sagebox_data:/data -v "$PWD/secrets:/run/secrets:ro" \
  -e SAGEBOX_PASSWORD_FILE=/run/secrets/password -e SAGEBOX_SECRET_KEY_FILE=/run/secrets/key \
  ghcr.io/wiresage/sagebox:latest
```

The same server runs without Docker: `sagebox serve --host 127.0.0.1`, with the same variables, or with `sagebox set-password` instead of a password file.

## Trying it against the RouterOS lab

The lab's ports are bound to the host's loopback, which a container cannot reach. Join the lab's network with an override file and use the container names (`routeros-a`, `routeros-b`, SSH port 22) as addresses:

```yaml
services:
  sagebox:
    networks: [default, lab]
networks:
  lab:
    external: true
    name: routeros-docker_routeros-net
```
