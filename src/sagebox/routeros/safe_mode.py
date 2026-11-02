"""RouterOS Safe Mode through an interactive SSH console.

Safe Mode is taken with Ctrl+X in an interactive console. While it is active, every change is held in memory only: when the
session ends without a commit (the user reverts, the app closes or crashes, the network drops) RouterOS reverts all of it.
A second Ctrl+X commits. The REST and binary APIs and exec channels cannot take Safe Mode, which is why SageBox talks SSH.

The shell owns a dedicated SSH connection so that closing it never disturbs the read session. Lab timings (RouterOS 7.25):
taking Safe Mode 1.1 s, closing it 2 s.
"""

from __future__ import annotations

import itertools
import time
from typing import Final

import paramiko

from sagebox.routeros.console import PROMPT, SAFE_PROMPT, Console
from sagebox.routeros.errors import RouterOSError
from sagebox.routeros.importer import ImportReport, parse_run, run_command
from sagebox.routeros.transport import Endpoint, open_transport

LOGIN_TIMEOUT: Final = 45.0  # a QEMU based CHR needs about 20 s just to draw its login banner
ENABLE_TIMEOUT: Final = 30.0
COMMIT_TIMEOUT: Final = 15.0
REVERT_WAIT: Final = 2.0  # RouterOS reverts asynchronously after the session ends

_counter = itertools.count(1)


class SafeModeError(RouterOSError):
    """Safe Mode could not be taken, or was not active when a command needed it."""


class SafeModeShell:
    def __init__(self, console: Console, transport: paramiko.Transport | None = None) -> None:
        self._console = console
        self._transport = transport
        self.active = False

    @classmethod
    def open(cls, endpoint: Endpoint) -> SafeModeShell:
        """Connect, log in to the console and take Safe Mode."""
        transport = open_transport(endpoint)
        try:
            channel = transport.open_session(timeout=10)
            channel.get_pty(term="dumb", width=220, height=50)
            channel.invoke_shell()
            channel.settimeout(1.0)
            shell = cls(Console(channel), transport)
            shell.enter()
            return shell
        except BaseException:
            transport.close()
            raise

    def enter(self) -> None:
        """Wait for the prompt (answering the first-login dialogs) and press Ctrl+X."""
        answered = {"license": False, "password": False}

        def react(text: str) -> None:
            # A fresh router asks about the license, and RouterOS 7.21+ asks for a new password on every login while the
            # admin password is empty. Both block for ever if unanswered. Decline the license and Ctrl+C the password
            # step: changing credentials behind the operator's back is not this tool's call.
            if not answered["license"] and "[Y/n]" in text:
                self._console.send("n")
                answered["license"] = True
            if not answered["password"] and "new password>" in text:
                self._console.send("\x03")
                answered["password"] = True

        self._console.read_until(
            lambda text: PROMPT.search(text) is not None, LOGIN_TIMEOUT, react=react, what="the console prompt"
        )
        self._console.send("\x18")
        # RouterOS 7.21+ confirms with "Taking Safe Mode session... Success!" and redraws the <SAFE> prompt only afterwards,
        # which on a slow console can take longer than any sane wait, so the confirmation counts as activation too.
        text = self._console.read_until(
            lambda t: "<SAFE>" in t or ("Safe Mode session" in t and "Success" in t),
            ENABLE_TIMEOUT,
            what="Safe Mode to start",
        )
        if "<SAFE>" not in text and "Success" not in text:
            raise SafeModeError(f"Safe Mode did not start: {text[-200:]!r}")
        self.active = True

    def run(self, command: str, timeout: float = 120.0) -> str:
        """Run one console line and return what it printed. A sentinel on its own line marks the end.

        The sentinel is a second line, not chained with ``;``: when the first command fails RouterOS drops the rest of its
        line, so a chained sentinel would never print and the call would wait for the timeout.
        """
        if not self.active:
            raise SafeModeError("Safe Mode is not active.")
        if any(ch in command for ch in "\r\n\x18\x03"):
            raise ValueError("a console line cannot contain line breaks or control characters")
        sentinel = f"__SBX_{next(_counter)}__"
        self._console.send(f'{command}\r:put "{sentinel}"\r')
        text = self._console.read_until(
            lambda t: any(line.strip() == sentinel for line in t.split("\n")),
            timeout,
            what="the command to finish",
        )
        head, _, _ = text.rpartition(sentinel)
        return head

    def import_script(self, file_name: str, timeout: float = 120.0) -> ImportReport:
        """Run an uploaded script with ``/import``. Stops at the first error, which the report names with its line."""
        return parse_run(self.run(run_command(file_name), timeout=timeout))

    def commit(self) -> None:
        """Ctrl+X again: leave Safe Mode and keep every change."""
        if not self.active:
            raise SafeModeError("Safe Mode is not active.")
        self._console.send("\x18")
        text = self._console.read_until(
            lambda t: PROMPT.search(t) is not None and SAFE_PROMPT.search(t) is None,
            COMMIT_TIMEOUT,
            what="Safe Mode to end",
        )
        self.active = False
        if "<SAFE>" in text.rsplit("\n", 1)[-1]:
            raise SafeModeError("RouterOS stayed in Safe Mode after the commit.")
        self.close()

    def rollback(self) -> None:
        """End the session without committing. RouterOS reverts everything done since Safe Mode was taken."""
        was_active = self.active
        self.close()
        if was_active:
            time.sleep(REVERT_WAIT)

    def close(self) -> None:
        self.active = False
        self._console.close()
        if self._transport is not None:
            self._transport.close()
            self._transport = None

    def __enter__(self) -> SafeModeShell:
        return self

    def __exit__(self, *exc: object) -> None:
        self.rollback()
