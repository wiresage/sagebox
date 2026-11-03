"""The script check. The only module that imports ``routeros_lsp`` (pinned), so API changes stay in one file.

Every RouterOS script is checked before it is shown for approval and again right before it is applied. Policy: ``error``
findings block a proposal (the agent gets them back and can fix the script); ``warning`` findings are shown on the approval
card. routeros-lsp prefers a missed error to a false one, and unknown-name findings are warnings because its command database
comes from a CHR and lacks hardware-specific menus.
"""

from __future__ import annotations

import bisect
from dataclasses import dataclass
from typing import Literal

from routeros_lsp.analyze import analyze

Severity = Literal["error", "warning", "information", "hint"]

#: Findings that are not worth showing on an approval card.
_QUIET = frozenset({"hint"})


@dataclass(frozen=True)
class ScriptFinding:
    rule: str
    message: str
    severity: str
    line: int  # 1-based
    column: int  # 1-based

    def to_dict(self) -> dict[str, str | int]:
        return {"rule": self.rule, "message": self.message, "severity": self.severity, "line": self.line, "column": self.column}


def _line_starts(text: str) -> list[int]:
    starts = [0]
    for index, char in enumerate(text):
        if char == "\n":
            starts.append(index + 1)
    return starts


def check_script(text: str, *, scope: str = "import") -> list[ScriptFinding]:
    """Check ``text`` the way routeros-lsp does. ``scope="import"``: every line is its own variable scope, as in an imported file."""
    analysis = analyze(text, scope=scope)
    starts = _line_starts(text)
    findings: list[ScriptFinding] = []
    for finding in analysis.findings:
        if finding.severity in _QUIET:
            continue
        line = bisect.bisect_right(starts, finding.start) - 1
        findings.append(
            ScriptFinding(
                rule=finding.rule,
                message=finding.message,
                severity=finding.severity,
                line=line + 1,
                column=finding.start - starts[line] + 1,
            )
        )
    return findings


def has_errors(findings: list[ScriptFinding]) -> bool:
    return any(f.severity == "error" for f in findings)


@dataclass(frozen=True)
class ResolvedCommand:
    """A command the script runs, with the full menu path RouterOS would resolve it to (abbreviations expanded)."""

    path: tuple[str, ...]
    line: int  # 1-based


def resolved_commands(text: str, *, scope: str = "import") -> list[ResolvedCommand]:
    """Every command in ``text`` with its canonical path, following ``/menu`` context lines, blocks and substitutions.

    ``/sys reb`` resolves to ``("system", "reboot")``, so a policy that matches on paths is not fooled by abbreviations.
    Words that do not resolve (an unknown menu) are missing from the list; ``check_script`` reports them as findings.
    """
    analysis = analyze(text, scope=scope)
    starts = _line_starts(text)
    resolutions = analysis.commands.resolutions if analysis.commands is not None else []
    return [
        ResolvedCommand(path=tuple(r.path), line=bisect.bisect_right(starts, r.start)) for r in resolutions if r.kind == "command"
    ]
