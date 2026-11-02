"""The console and the Safe Mode shell, driven by a scripted channel that replays what the lab's RouterOS printed."""

from __future__ import annotations

import re

import pytest

from sagebox.routeros import safe_mode
from sagebox.routeros.console import Console, ConsoleTimeout, clean
from sagebox.routeros.safe_mode import SafeModeError, SafeModeShell

PROMPT = "[admin@RouterA-NL] > "
SAFE = "[admin@RouterA-NL] <SAFE> "


class ScriptedChannel:
    """Plays the part of the RouterOS console. ``rules`` map what is sent to what comes back."""

    def __init__(self, initial: str) -> None:
        self.incoming: list[bytes] = [initial.encode()]
        self.sent: list[str] = []
        self.closed = False
        self.safe = False
        self.import_output = ""

    def send(self, data: bytes) -> int:
        text = data.decode()
        self.sent.append(text)
        if text == "\x18":
            if not self.safe:
                self.safe = True
                self.incoming.append(f"\r\nTaking Safe Mode session... Success!\r\n\r\r\r\r\r{SAFE}".encode())
            else:
                self.safe = False
                self.incoming.append(f"\r\nSafe Mode released\r\n\r\r\r{PROMPT}".encode())
        elif text == "n":
            self.incoming.append(f"\r\n\r\n{PROMPT}".encode())
        elif text == "\x03":
            self.incoming.append(f"\r\n{PROMPT}".encode())
        else:
            match = re.fullmatch(r'(?P<cmd>.*)\r:put "(?P<tag>__SBX_\d+__)"\r', text, re.DOTALL)
            if match:
                prompt = SAFE if self.safe else PROMPT
                body = self.import_output if match["cmd"].startswith("/import") else ""
                self.incoming.append(
                    f'{match["cmd"]}\r{prompt}{match["cmd"]}\r\n\r{body}\r\r\r{prompt}:put "{match["tag"]}":put "{match["tag"]}"\r\n\r{match["tag"]}\r\n\r\r\r{prompt}'.encode()
                )
        return len(data)

    def recv_ready(self) -> bool:
        return bool(self.incoming)

    def recv(self, nbytes: int) -> bytes:
        return self.incoming.pop(0) if self.incoming else b""

    def close(self) -> None:
        self.closed = True


@pytest.fixture(autouse=True)
def quick_waits(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(safe_mode, "REVERT_WAIT", 0.0)
    monkeypatch.setattr(safe_mode, "LOGIN_TIMEOUT", 1.0)
    monkeypatch.setattr(safe_mode, "ENABLE_TIMEOUT", 1.0)
    monkeypatch.setattr(safe_mode, "COMMIT_TIMEOUT", 1.0)


def make_shell(initial: str | None = None) -> tuple[SafeModeShell, ScriptedChannel]:
    channel = ScriptedChannel(
        initial if initial is not None else f"  https://www.mikrotik.com/\r\n\r\nPress F1 for help\r\n\r\r\r{PROMPT}"
    )
    return SafeModeShell(Console(channel)), channel


def test_clean_strips_escapes_and_normalises_line_ends() -> None:
    assert clean("a\x1b[1mb\x1b[0m\r\nc\rd") == "ab\nc\nd"


def test_enter_takes_safe_mode() -> None:
    shell, channel = make_shell()
    shell.enter()
    assert shell.active
    assert channel.sent == ["\x18"]


def test_terminal_probes_are_answered() -> None:
    shell, channel = make_shell(f"\x1b[6n\x1bZ\x1b[c{PROMPT}")
    shell.enter()
    assert channel.sent[:3] == ["\x1b[50;220R", "\x1b[?6c", "\x1b[?6c"]


def test_first_login_dialogs_are_declined() -> None:
    shell, channel = make_shell("Do you want to see the software license? [Y/n]:")
    channel.incoming.append(b"\r\nnew password>")
    # the prompt only shows up after both dialogs were answered
    original_send = channel.send

    def send(data: bytes) -> int:
        result = original_send(data)
        if data == b"\x03":
            channel.incoming.append(f"\r\n{PROMPT}".encode())
        return result

    channel.send = send  # type: ignore[method-assign]
    shell.enter()
    assert channel.sent[:2] == ["n", "\x03"]
    assert shell.active


def test_enter_times_out_without_a_prompt() -> None:
    shell, _ = make_shell("nothing useful\r\n")
    with pytest.raises(ConsoleTimeout):
        shell.enter()
    assert not shell.active


def test_run_returns_the_output_up_to_the_sentinel() -> None:
    shell, channel = make_shell()
    shell.enter()
    channel.import_output = "#line 1\r\n/ip address add address=1.2.3.4/32 interface=nonexistent\r\nScript Error: boom\r\n"
    out = shell.run("/import file-name=x.rsc verbose=yes")
    assert "Script Error: boom" in out
    assert "__SBX_" not in out.splitlines()[-1] or out.strip().endswith(">")
    assert channel.sent[-1].startswith("/import file-name=x.rsc verbose=yes\r:put ")


def test_import_script_parses_the_report() -> None:
    shell, channel = make_shell()
    shell.enter()
    channel.import_output = "#line 1\r\n/ip address add address=1.2.3.4/32 interface=nonexistent\r\nScript Error: input does not match any value of interface\r\n"
    report = shell.import_script("x.rsc")
    assert not report.ok
    assert report.problems[0].line == 1
    channel.import_output = "#line 1\r\n/interface vlan add name=a vlan-id=2 interface=ether1\r\n"
    assert shell.import_script("x.rsc").ok


def test_sentinels_are_unique_per_call() -> None:
    shell, channel = make_shell()
    shell.enter()
    shell.run("/system identity print")
    shell.run("/system identity print")
    tags = [re.search(r"__SBX_\d+__", s) for s in channel.sent if "__SBX_" in s]
    assert tags[0] is not None and tags[1] is not None
    assert tags[0].group() != tags[1].group()


def test_commands_with_line_breaks_are_refused() -> None:
    shell, _ = make_shell()
    shell.enter()
    with pytest.raises(ValueError):
        shell.run("/system identity print\r/system reboot")


def test_run_needs_safe_mode() -> None:
    shell, _ = make_shell()
    with pytest.raises(SafeModeError):
        shell.run("/system identity print")


def test_commit_leaves_safe_mode_and_closes() -> None:
    shell, channel = make_shell()
    shell.enter()
    shell.commit()
    assert not shell.active
    assert channel.closed
    assert channel.sent[-1] == "\x18"


def test_rollback_closes_without_a_second_ctrl_x() -> None:
    shell, channel = make_shell()
    shell.enter()
    shell.rollback()
    assert not shell.active
    assert channel.closed
    assert channel.sent.count("\x18") == 1


def test_commit_without_safe_mode_is_an_error() -> None:
    shell, _ = make_shell()
    with pytest.raises(SafeModeError):
        shell.commit()
