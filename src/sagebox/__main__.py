"""Command line entry point: ``sagebox`` and ``python -m sagebox``."""

from __future__ import annotations

import argparse
import os
import sys
import time
from collections.abc import Sequence

from sagebox import __version__


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="sagebox", description="AI-native desktop manager for MikroTik RouterOS.")
    parser.add_argument("--version", action="version", version=f"sagebox {__version__}")
    sub = parser.add_subparsers(dest="command")

    serve = sub.add_parser("serve", help="run the web server without the desktop window, and open it in a browser")
    serve.add_argument("--port", type=int, default=0, help="port on 127.0.0.1 (default: a free one)")
    serve.add_argument("--demo", action="store_true", help="use fake routers and an in-memory keychain, no hardware needed")
    serve.add_argument("--dev", action="store_true", help="also accept the Vite dev server (http://localhost:5173) as an origin")
    return parser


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


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "serve":
        return serve(args.port, args.demo, args.dev)
    parser.print_usage(sys.stderr)
    print("sagebox: the desktop window arrives in a later slice; use `sagebox serve` for now.", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
