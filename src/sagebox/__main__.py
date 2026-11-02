"""Command line entry point: ``sagebox`` and ``python -m sagebox``."""

from __future__ import annotations

import argparse
import logging
import logging.handlers
import os
import sys
import time
from collections.abc import Sequence

from sagebox import __version__


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="sagebox", description="AI-native desktop manager for MikroTik RouterOS.")
    parser.add_argument("--version", action="version", version=f"sagebox {__version__}")
    parser.add_argument("--demo", action="store_true", help="use fake routers and an in-memory keychain, no hardware needed")
    sub = parser.add_subparsers(dest="command", metavar="{serve,self-test}")

    serve = sub.add_parser("serve", help="run the web server without the desktop window, and open it in a browser")
    serve.add_argument("--port", type=int, default=0, help="port on 127.0.0.1 (default: a free one)")
    serve.add_argument("--demo", action="store_true", help="use fake routers and an in-memory keychain, no hardware needed")
    serve.add_argument("--dev", action="store_true", help="also accept the Vite dev server (http://localhost:5173) as an origin")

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
    configure_logging()
    if args.command == "serve":
        return serve(args.port, args.demo, args.dev)
    if args.command == "self-test":
        from sagebox import selftest

        return selftest.run(window=not args.no_window, no_sandbox=args.no_sandbox)
    return desktop(args.demo)


if __name__ == "__main__":
    raise SystemExit(main())
