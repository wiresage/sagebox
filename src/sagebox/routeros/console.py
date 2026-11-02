"""A scripted interactive RouterOS console (used for Safe Mode).

The RouterOS console treats the SSH channel as a real terminal. It measures the screen by moving the cursor to the extremes and
asking where it ended up, and probes the terminal type; if nothing answers, the console stays half-initialised. This class
answers those probes like a healthy 220x50 VT and cleans the output. The approach and the prompt handling follow
mikrotik-mcp's ``SafeModeManager``, which was verified against RouterOS 7.21 to 7.25.
"""

from __future__ import annotations

import contextlib
import re
import time
from collections.abc import Callable
from typing import Protocol

from sagebox.routeros.errors import RouterConnectionError

_ANSI = re.compile(r"\x1b(?:\[[0-9;]*[mABCDEFGHJKLMSTfhilmnprsu]|[()][0-9A-Za-z]|\[?\?[0-9]+[hl]|\[\d*[ABCDEFGHJKLMST]|\[c|Z)")

#: Probes the console sends and the answers of a healthy 220x50 VT.
TERMINAL_QUERIES = (
    ("\x1b[6n", "\x1b[50;220R"),  # DSR: report the cursor position
    ("\x1bZ", "\x1b[?6c"),  # DECID: identify the terminal
    ("\x1b[c", "\x1b[?6c"),  # DA: device attributes
)

#: The prompt, at the end of the output: ``[admin@MikroTik] > `` or, in Safe Mode, ``[admin@MikroTik] <SAFE> ``.
PROMPT = re.compile(r"\[[^\]\r\n]+@[^\]\r\n]+\] (?:<SAFE> |> )$")
SAFE_PROMPT = re.compile(r"\[[^\]\r\n]+@[^\]\r\n]+\] <SAFE> $")


class ShellChannel(Protocol):
    """The part of a paramiko channel the console uses (tests use a scripted fake)."""

    def send(self, data: bytes) -> int: ...

    def recv_ready(self) -> bool: ...

    def recv(self, nbytes: int) -> bytes: ...

    def close(self) -> None: ...


class ConsoleTimeout(RouterConnectionError):
    """The console did not produce what was expected in time. ``partial`` is what arrived."""

    def __init__(self, message: str, partial: str) -> None:
        super().__init__(message)
        self.partial = partial


def clean(text: str) -> str:
    """Strip escape sequences and normalise line ends to ``\\n``."""
    return _ANSI.sub("", text).replace("\r\n", "\n").replace("\r", "\n")


class Console:
    def __init__(self, channel: ShellChannel) -> None:
        self._channel = channel

    def send(self, text: str) -> None:
        self._channel.send(text.encode("utf-8"))

    def read_until(
        self,
        done: Callable[[str], bool],
        timeout: float,
        *,
        react: Callable[[str], None] | None = None,
        what: str = "the console",
    ) -> str:
        """Read until ``done(cleaned text)`` is true. ``react`` sees the cleaned text after every chunk (dialogs to answer)."""
        buffer = ""
        answered: dict[str, int] = {}
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if self._channel.recv_ready():
                buffer += self._channel.recv(4096).decode("utf-8", errors="replace")
                self._answer_queries(buffer, answered)
                text = clean(buffer)
                if react is not None:
                    react(text)
                if done(text):
                    return text
            else:
                time.sleep(0.03)
        raise ConsoleTimeout(f"Timed out waiting for {what}.", clean(buffer))

    def _answer_queries(self, buffer: str, answered: dict[str, int]) -> None:
        # Counted against the whole buffer, so a probe split across two reads is still answered once its tail arrives.
        for query, reply in TERMINAL_QUERIES:
            seen = buffer.count(query)
            for _ in range(seen - answered.get(query, 0)):
                self._channel.send(reply.encode("utf-8"))
            answered[query] = seen

    def close(self) -> None:
        with contextlib.suppress(Exception):  # closing a dead channel must never raise
            self._channel.close()
