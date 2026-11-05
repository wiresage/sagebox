"""What the change engine refuses to apply, whoever asks: the model, a generated form or a person.

The checks run on the script as the router will read it, through the routeros-lsp command resolver, so ``/sys reb`` is seen as
``/system reboot``. They protect two promises: that the approved text is everything that runs, and that Safe Mode can undo it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from sagebox.routeros.lsp import ScriptFinding, check_script, has_errors, resolved_commands

MAX_LINES = 200
MAX_CHARS = 20_000

#: Command paths that are refused, matched as prefixes. The reason is shown to the model and the person.
FORBIDDEN: dict[tuple[str, ...], str] = {
    ("system", "reboot"): "A reboot ends the session and Safe Mode cannot protect it. Restart the router yourself.",
    ("system", "shutdown"): "A shutdown cannot be undone from here. Do it yourself.",
    ("system", "reset-configuration"): "A configuration reset cannot be undone by Safe Mode. Do it yourself.",
    ("system", "backup", "load"): "Restoring a backup replaces the configuration and reboots. Do it yourself.",
    ("system", "package"): "Package changes need a reboot and cannot be undone by Safe Mode.",
    ("system", "upgrade"): "Upgrades need a reboot and cannot be undone by Safe Mode.",
    ("system", "routerboard", "upgrade"): "Firmware upgrades need a reboot and cannot be undone by Safe Mode.",
    ("system", "license"): "Licensing is not part of a change.",
    ("system", "device-mode"): "Device mode changes need physical confirmation on the router.",
    ("system", "script", "run"): "Running a stored script hides what it does from the approval. Put its commands in the change.",
    ("tool", "fetch"): "Downloading files hides what will run. It is not part of a change.",
    ("import",): "Importing a file hides what will run from the approval. Put its commands in the change.",
    ("execute",): "':execute' runs code that the approval does not show. Put the commands in the change.",
}


#: The command database comes from a CHR and lacks hardware-only menus (``/system routerboard``, ``/system upgrade``), so a
#: statement the resolver cannot place is also read for these words. A match is refused, because a wrong guess here costs a reboot.
_RISKY_WORDS = ("reboot", "shutdown", "reset-configuration", "upgrade", "downgrade")
_RISKY_WORD = re.compile(rf"(?<![\w-])({'|'.join(_RISKY_WORDS)})(?![\w-])", re.IGNORECASE)
_STRING = re.compile(r'"(?:\\.|[^"\\])*"')
_COMMENT = re.compile(r"(^|\s)#.*$")
#: Brackets and separators that can stick to a word, and what a menu word looks like. A word with ``=``, ``:`` or ``$`` in it is a
#: parameter, a scripting command or a variable and is not read as a menu word.
_STICKY = re.compile(r"[\[\]{}();]")
_MENU_WORD = re.compile(r"[a-z][a-z-]+")


def _code(line: str) -> str:
    """The line without quoted text and comments, so ``comment="reboot later"`` is not a reboot."""
    return _COMMENT.sub("", _STRING.sub('""', line))


def _risky(line: str) -> tuple[str, str] | None:
    """What an unplaced command says and the risky word it means, if it spells one out or could be short for one.

    RouterOS takes any unambiguous prefix of a word, so ``/sys rout upg`` is ``/system routerboard upgrade``. The command database
    cannot say which words a hardware-only menu has, so a bare word that starts a risky word is read as that word.
    """
    code = _code(line)
    spelled = _RISKY_WORD.search(code)
    if spelled:
        word = spelled.group(1).lower()
        return word, word
    for token in re.split(r"[\s/]+", _STICKY.sub(" ", code).lower()):
        if _MENU_WORD.fullmatch(token):
            for word in _RISKY_WORDS:
                if word.startswith(token):
                    return token, word
    return None


@dataclass(frozen=True)
class Refusal:
    line: int
    command: str
    reason: str

    def to_dict(self) -> dict[str, str | int]:
        return {"line": self.line, "command": self.command, "reason": self.reason}


@dataclass(frozen=True)
class Assessment:
    findings: list[ScriptFinding]
    refusals: list[Refusal]
    #: Lines with a command the script check could not place in the RouterOS command tree.
    unresolved: list[int]

    @property
    def blocked(self) -> bool:
        return has_errors(self.findings) or bool(self.refusals)


def check_shape(script: str) -> str | None:
    """A reason the text is not a script SageBox will take, or None."""
    if not script.strip():
        return "The script is empty."
    if len(script) > MAX_CHARS or script.count("\n") + 1 > MAX_LINES:
        return f"The script is too long. A change holds at most {MAX_LINES} lines and {MAX_CHARS} characters; split it."
    if any(ord(ch) < 32 and ch not in "\n\r\t" for ch in script):
        return "The script contains control characters."
    if "***" in script:
        return "The script contains a masked secret (***). Never write secrets in a script; the person sets them on the router."
    return None


def assess(script: str) -> Assessment:
    findings = check_script(script)
    refusals: list[Refusal] = []
    lines = script.split("\n")
    for command in resolved_commands(script):
        for prefix, reason in FORBIDDEN.items():
            if command.path[: len(prefix)] == prefix:
                text = lines[command.line - 1].strip() if 0 < command.line <= len(lines) else "/".join(command.path)
                refusals.append(Refusal(command.line, text[:120], reason))
                break
    unresolved = sorted({f.line for f in findings if f.rule in ("schema/unknown-command", "schema/ambiguous-name")})
    for number in unresolved:
        text = lines[number - 1] if 0 < number <= len(lines) else ""
        risky = _risky(text)
        if risky:
            said, word = risky
            meant = "" if said == word else f" (short for '{word}')"
            reason = (
                f"'{said}'{meant} in a command that could not be checked. Reboots, resets and upgrades are not part of a change."
            )
            refusals.append(Refusal(number, text.strip()[:120], reason))
    return Assessment(findings=findings, refusals=refusals, unresolved=unresolved)
