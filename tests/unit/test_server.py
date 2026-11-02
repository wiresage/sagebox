"""Starting and stopping the local server."""

from __future__ import annotations

import pytest

from sagebox.server import start_server
from sagebox.state import build_state


def test_a_second_server_cannot_take_over_a_running_ones_port() -> None:
    first = start_server(build_state(demo=True))
    try:
        with pytest.raises(OSError):
            start_server(build_state(demo=True), port=first.port)
    finally:
        first.stop()
