"""What server mode needs before it may listen on the network. Everything comes from the environment (docs/security.md).

A server refuses to start when it could not keep secrets sealed, or was told to send the
login cookie over plain HTTP to another machine.
"""

from __future__ import annotations

import os
from collections.abc import Mapping, MutableMapping
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

from sagebox.auth import DEFAULT_PASSWORD, MIN_PASSWORD_CHARS

ENV_PUBLIC_URL = "SAGEBOX_PUBLIC_URL"
ENV_ALLOWED_HOSTS = "SAGEBOX_ALLOWED_HOSTS"
ENV_PASSWORD_FILE = "SAGEBOX_PASSWORD_FILE"
ENV_KEY = "SAGEBOX_SECRET_KEY"
ENV_KEY_FILE = "SAGEBOX_SECRET_KEY_FILE"

_LOOPBACK = ("localhost", "127.0.0.1", "[::1]")
_DEFAULT_PORTS = {"http": 80, "https": 443}


class ConfigError(ValueError):
    """The server must not start. The message says what to set."""


@dataclass(frozen=True)
class ServerConfig:
    #: The address people open, for example ``https://sagebox.home.lan``.
    public_url: str
    #: Accepted ``Host`` headers.
    hosts: frozenset[str]
    #: Accepted ``Origin`` headers.
    origins: frozenset[str]
    #: The owner's password from the mounted file, or None to use the one saved with ``sagebox set-password`` (or the default).
    password: str | None

    @property
    def https(self) -> bool:
        return self.public_url.startswith("https://")


def _read_secret_file(path: str, what: str) -> str:
    try:
        value = Path(path).read_text(encoding="utf-8")
    except OSError as exc:
        raise ConfigError(
            f"The {what} file {path} cannot be read ({exc.strerror}). The server runs as an ordinary user; a mounted file "
            "has to be readable by it, for example chmod 644 inside a folder only you can open."
        ) from exc
    return value.rstrip("\r\n")


def _netlocs(scheme: str, host: str, port: int) -> set[str]:
    """The ways a browser may write a host and port: the default port of the scheme is usually left out."""
    names = {f"{host}:{port}"}
    if port == _DEFAULT_PORTS[scheme]:
        names.add(host)
    return names


def parse_origin(url: str) -> tuple[str, str, int]:
    parts = urlsplit(url.strip().rstrip("/"))
    if parts.scheme not in _DEFAULT_PORTS or not parts.hostname or parts.path or parts.query or parts.username:
        raise ConfigError(f"{ENV_PUBLIC_URL} must look like https://sagebox.example or http://localhost:8765, not {url!r}.")
    host = f"[{parts.hostname}]" if ":" in parts.hostname else parts.hostname
    try:
        port = parts.port or _DEFAULT_PORTS[parts.scheme]
    except ValueError as exc:
        raise ConfigError(f"{ENV_PUBLIC_URL} has a port that is not a number: {url!r}.") from exc
    return parts.scheme, host, port


def load_config(environment: Mapping[str, str], *, port: int) -> ServerConfig:
    scheme, host, public_port = parse_origin(environment.get(ENV_PUBLIC_URL) or f"http://localhost:{port}")
    if scheme == "http" and host not in _LOOPBACK:
        raise ConfigError(
            f"{ENV_PUBLIC_URL} is plain HTTP to another machine. The login cookie is only sent over HTTPS: put SageBox behind "
            "a reverse proxy with HTTPS (docker compose --profile https) and use its https:// address."
        )
    public = f"{scheme}://{host}" + ("" if public_port == _DEFAULT_PORTS[scheme] else f":{public_port}")

    hosts = _netlocs(scheme, host, public_port)
    origins = {public}
    if host in _LOOPBACK:
        for name in _LOOPBACK:
            hosts |= _netlocs(scheme, name, public_port)
            origins |= {f"{scheme}://{n}" for n in _netlocs(scheme, name, public_port)}
    # The port the server listens on, over loopback: the health check of the container.
    for name in _LOOPBACK:
        hosts.add(f"{name}:{port}")
        origins.add(f"http://{name}:{port}")

    for extra in (item.strip() for item in environment.get(ENV_ALLOWED_HOSTS, "").split(",")):
        if not extra:
            continue
        if "/" in extra or "*" in extra:
            raise ConfigError(f"{ENV_ALLOWED_HOSTS} takes host names with an optional port, not {extra!r}.")
        hosts.add(extra)
        origins.add(f"https://{extra}")

    password = None
    if environment.get(ENV_PASSWORD_FILE):
        password = _read_secret_file(environment[ENV_PASSWORD_FILE], "password")
        if password != DEFAULT_PASSWORD and len(password) < MIN_PASSWORD_CHARS:
            raise ConfigError(f"The password in {ENV_PASSWORD_FILE} must be at least {MIN_PASSWORD_CHARS} characters.")
    return ServerConfig(public_url=public, hosts=frozenset(hosts), origins=frozenset(origins), password=password)


def take_secret_key(environment: MutableMapping[str, str] | None = None, *, data_dir: Path) -> str:
    """The key of the secret store. A key passed in the environment is removed from it, so no child process inherits it."""
    environment = os.environ if environment is None else environment
    value = environment.pop(ENV_KEY, "")
    path = environment.get(ENV_KEY_FILE, "")
    if path:
        if Path(path).resolve().is_relative_to(data_dir.resolve()):
            raise ConfigError(f"{ENV_KEY_FILE} must not be inside the data folder: the key would lie next to what it protects.")
        value = _read_secret_file(path, "secret key")
    if not value:
        raise ConfigError(
            f"Server mode needs a key to encrypt router passwords and API keys. Set {ENV_KEY_FILE} to a file that holds one "
            f"(openssl rand -base64 32), or set {ENV_KEY}."
        )
    return value
