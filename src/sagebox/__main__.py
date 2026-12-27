"""Command line entry point: ``sagebox`` and ``python -m sagebox``."""

from __future__ import annotations

import argparse
import getpass
import logging
import logging.handlers
import os
import signal
import sys
import threading
import time
from collections.abc import Sequence

from sagebox import __version__

SERVER_PORT = 8765


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="sagebox", description="AI-native desktop manager for MikroTik RouterOS.")
    parser.add_argument("--version", action="version", version=f"sagebox {__version__}")
    parser.add_argument("--demo", action="store_true", help="use fake routers and an in-memory keychain, no hardware needed")
    sub = parser.add_subparsers(dest="command", metavar="{serve,set-password,self-test}")

    serve = sub.add_parser("serve", help="run the web server without the desktop window, and open it in a browser")
    serve.add_argument(
        "--host",
        help="server mode: listen on this address (0.0.0.0 for all) and ask for the owner's password instead of a one-time token",
    )
    serve.add_argument("--port", type=int, default=0, help=f"port (default: a free one, in server mode {SERVER_PORT})")
    serve.add_argument("--demo", action="store_true", help="use fake routers and an in-memory keychain, no hardware needed")
    serve.add_argument("--dev", action="store_true", help="also accept the Vite dev server (http://localhost:5173) as an origin")

    sub.add_parser("set-password", help="set the owner's password of server mode (asks twice, or reads one line from stdin)")

    test = sub.add_parser("self-test", help="check that the app starts and everything it needs is present (no router needed)")
    test.add_argument("--no-window", action="store_true", help="skip the Qt WebEngine window check")
    test.add_argument(
        "--no-sandbox", action="store_true", help="turn the Chromium sandbox off, for containers and CI runners only"
    )
    sub.add_parser("mcp-mikrotik", help=argparse.SUPPRESS)  # started by the agent, not by a person
    return parser


def ensure_streams() -> None:
    """A windowed (frozen) app on Windows has no stdout or stderr; libraries that print would crash on ``None``."""
    for name in ("stdout", "stderr"):
        if getattr(sys, name) is None:
            setattr(sys, name, open(os.devnull, "w"))  # noqa: SIM115 (kept open for the life of the process)


def configure_logging() -> None:
    from sagebox import paths

    handlers: list[logging.Handler] = []
    try:
        log_dir = paths.data_dir() / "logs"
        log_dir.mkdir(parents=True, exist_ok=True)
        handlers.append(
            logging.handlers.RotatingFileHandler(log_dir / "sagebox.log", maxBytes=1_000_000, backupCount=3, encoding="utf-8")
        )
    except OSError:
        pass
    if sys.stderr is not None and not sys.stderr.closed:
        handlers.append(logging.StreamHandler(sys.stderr))
    logging.getLogger("httpx").setLevel(logging.WARNING)  # one INFO line per request is noise
    logging.getLogger("httpcore").setLevel(logging.WARNING)
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s", handlers=handlers, force=True
    )


def serve(port: int, demo: bool, dev: bool) -> int:
    from sagebox.server import DEV_ORIGINS, start_server
    from sagebox.state import build_state

    # SAGEBOX_TOKEN fixes the token for tests and development. A real run generates a fresh one.
    running = start_server(
        build_state(demo=demo),
        port=port,
        token=os.environ.get("SAGEBOX_TOKEN") or None,
        dev_origins=DEV_ORIGINS if dev else (),
    )
    print(f"SageBox is running{' in demo mode' if demo else ''}. Open this address in a browser:\n\n  {running.url}\n")
    print("The address carries a one-time token for this run. Press Ctrl+C to stop.", flush=True)
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        pass
    finally:
        running.stop()
    return 0


def set_password() -> int:
    from sagebox import paths
    from sagebox.auth import PasswordStore
    from sagebox.db import Database

    store = PasswordStore(Database(paths.database_path()))
    try:
        if sys.stdin.isatty():
            password = getpass.getpass("New password: ")
            if getpass.getpass("The same again: ") != password:
                print("sagebox: the two passwords differ.", file=sys.stderr)
                return 2
        else:
            password = sys.stdin.readline().rstrip("\r\n")
        store.set(password)
    except ValueError as exc:
        print(f"sagebox: {exc}", file=sys.stderr)
        return 2
    print("The password is saved. A running server takes it for new sign-ins; restart it to sign out open sessions.")
    return 0


def serve_network(host: str, port: int, demo: bool) -> int:
    """Server mode: for a container or a home server. The owner signs in with a password."""
    from sagebox import paths
    from sagebox.auth import NoPassword, PasswordStore
    from sagebox.db import Database
    from sagebox.secrets import KeychainUnavailable
    from sagebox.server import start_server
    from sagebox.server_config import ConfigError, load_config, take_secret_key
    from sagebox.state import build_state

    try:
        config = load_config(os.environ, port=port)
        key = "" if demo else take_secret_key(data_dir=paths.data_dir())
        # The first run from a terminal can set the password here; a container without one says how.
        unset = config.password is None and not demo and PasswordStore(Database(paths.database_path())).get() is None
        if unset and sys.stdin.isatty() and set_password() != 0:
            return 2
        state = build_state(demo=demo, server=config, secret_key=key)
        running = start_server(state, host=host, port=port, server=config)
    except (ConfigError, NoPassword, KeychainUnavailable, ValueError) as exc:
        print(f"sagebox: not starting. {exc}", file=sys.stderr)
        return 2
    print(f"SageBox is running in server mode. Open {config.public_url} and sign in.", flush=True)
    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    try:
        while running.alive and not stop.wait(1):
            pass
    except KeyboardInterrupt:
        pass
    finally:
        running.stop()  # reverts what Safe Mode still holds
    return 0


def desktop(demo: bool) -> int:
    try:
        from sagebox.desktop.shell import run_desktop
    except ImportError as exc:
        print(
            f"sagebox: the desktop window needs PySide6 ({exc}). Install it with `pip install 'sagebox[desktop]'`, "
            "or run `sagebox serve` and open the address it prints in a browser.",
            file=sys.stderr,
        )
        return 2
    return run_desktop(demo=demo)


def main(argv: Sequence[str] | None = None) -> int:
    ensure_streams()
    args = build_parser().parse_args(argv)
    if args.command == "mcp-mikrotik":
        from sagebox.agent import mcp_child

        mcp_child.main()  # speaks MCP on stdout: nothing else may print
        return 0
    if args.command == "set-password" or (args.command == "serve" and args.host is not None):
        os.umask(0o077)  # before the first file: the data folder holds chats, logs and the change history
    configure_logging()
    if args.command == "set-password":
        return set_password()
    if args.command == "serve":
        if args.host is None:
            return serve(args.port, args.demo, args.dev)
        if args.dev:
            print("sagebox: --dev is for local development and cannot be used with --host.", file=sys.stderr)
            return 2
        return serve_network(args.host, args.port or SERVER_PORT, args.demo)
    if args.command == "self-test":
        from sagebox import selftest

        return selftest.run(window=not args.no_window, no_sandbox=args.no_sandbox)
    return desktop(args.demo)


if __name__ == "__main__":
    raise SystemExit(main())
