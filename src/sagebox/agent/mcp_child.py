"""The child process that serves mikrotik-mcp to the agent.

``mcp_bridge`` starts it as ``sagebox mcp-mikrotik``. The parent passes the router list in ``MIKROTIK_INVENTORY`` and the SSH host
keys SageBox pinned in ``SAGEBOX_PINNED_KEYS``; both live only in this process's environment. Compared with running mikrotik-mcp
by hand, three things differ:

* read-only mode and secret hiding are forced on, whatever the environment says;
* mikrotik-mcp accepts any SSH host key; here it accepts only the key SageBox pinned for that router, so a router that changed its
  key, or was never confirmed in SageBox, is refused;
* nothing but the MCP protocol goes to stdout.
"""

from __future__ import annotations

import functools
import hmac
import json
import os
import sys
from collections.abc import Mapping

import paramiko

from sagebox.routeros.transport import fingerprint

ENV_PINS = "SAGEBOX_PINNED_KEYS"


def known_hosts_name(host: str, port: int) -> str:
    """The name paramiko gives a server when it asks about its host key."""
    return host if port == 22 else f"[{host}]:{port}"


class PinnedHostKeys(paramiko.MissingHostKeyPolicy):
    def __init__(self, pins: Mapping[str, str]) -> None:
        self._pins = dict(pins)

    def missing_host_key(self, client: paramiko.SSHClient, hostname: str, key: paramiko.PKey) -> None:
        expected = self._pins.get(hostname)
        if expected is None:
            raise paramiko.SSHException(
                f"The SSH host key of {hostname} is not pinned in SageBox. Open the router in SageBox once and confirm its key."
            )
        if not hmac.compare_digest(expected, fingerprint(key)):
            raise paramiko.SSHException(
                f"The SSH host key of {hostname} does not match the one pinned in SageBox. Check the router before you trust it."
            )


def main() -> None:
    os.environ["MIKROTIK_READ_ONLY"] = "true"
    os.environ["MIKROTIK_SENSITIVE_HIDING"] = "true"
    os.environ["MIKROTIK_MCP__TRANSPORT"] = "stdio"
    pins = json.loads(os.environ.pop(ENV_PINS, "{}"))
    # mikrotik-mcp calls ``paramiko.AutoAddPolicy()`` for every connection; hand it the pinned policy instead.
    paramiko.AutoAddPolicy = functools.partial(PinnedHostKeys, pins)  # type: ignore[misc,assignment]
    sys.argv = ["mcp-server-mikrotik"]
    from mcp_mikrotik.server import main as serve  # type: ignore[import-untyped]

    serve()


if __name__ == "__main__":
    main()
