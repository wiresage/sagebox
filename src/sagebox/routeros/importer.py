"""Running a script on a router with ``/import``.

``/import file-name=x.rsc verbose=yes`` prints ``#line N`` and the statement for every statement it runs, and stops at the
first error with ``Script Error: <message>``. With ``dry-run`` it only checks: it reports bad command names and bad
parameters with line and column and runs nothing (checked on RouterOS 7.23.8 and 7.25). It does not check values, so a
non-existing interface name passes a dry run and fails in the real run.

SageBox applies an approved change by uploading the exact approved text and importing it inside Safe Mode. That avoids
typing long commands into a console that echoes them, supports blocks, and gives an exact line for an error.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

_LINE_MARKER = re.compile(r"^#line (\d+)(?:\.\.(\d+))?$")
_POSITION = re.compile(r"^(?P<message>.*) \(line (?P<line>\d+) column (?P<column>\d+)\)$")
_SCRIPT_ERROR = re.compile(r"^Script Error: (?P<message>.*)$")
_NO_ERRORS = "No syntax errors found in the import file"


@dataclass(frozen=True)
class ImportProblem:
    message: str
    line: int | None = None
    column: int | None = None


@dataclass(frozen=True)
class ImportReport:
    ok: bool
    problems: list[ImportProblem] = field(default_factory=list)
    lines_run: int = 0  # for a real run: the last statement line that was started
    raw: str = ""

    def summary(self) -> str:
        if self.ok:
            return "no problems"
        return "; ".join(f"line {p.line}: {p.message}" if p.line else p.message for p in self.problems)


def import_file_name(change_id: str) -> str:
    """A file name that cannot collide with the user's files: ``sagebox-<first 12 hex of the id>.rsc``."""
    return f"sagebox-{re.sub(r'[^0-9a-f]', '', change_id.lower())[:12]}.rsc"


def dry_run_command(file_name: str) -> str:
    return f"/import file-name={file_name} verbose=yes dry-run"


def run_command(file_name: str) -> str:
    return f"/import file-name={file_name} verbose=yes"


def parse_dry_run(output: str) -> ImportReport:
    """Parse the answer of a dry run."""
    lines = [line.rstrip() for line in output.replace("\r\n", "\n").replace("\r", "\n").split("\n")]
    problems: list[ImportProblem] = []
    for line in lines:
        match = _POSITION.match(line)
        if match:
            problems.append(ImportProblem(match["message"], int(match["line"]), int(match["column"])))
    if problems:
        return ImportReport(ok=False, problems=problems, raw=output)
    if _NO_ERRORS in output:
        return ImportReport(ok=True, raw=output)
    other = next((m["message"] for m in map(_SCRIPT_ERROR.match, lines) if m), None)
    return ImportReport(
        ok=False, problems=[ImportProblem(other or output.strip()[:300] or "no answer from the router")], raw=output
    )


def parse_run(output: str) -> ImportReport:
    """Parse the answer of a real run (the part of the console text between the import command and the sentinel)."""
    lines = [line.rstrip() for line in output.replace("\r\n", "\n").replace("\r", "\n").split("\n")]
    last_line = 0
    for line in lines:
        marker = _LINE_MARKER.match(line.strip())
        if marker:
            last_line = int(marker.group(2) or marker.group(1))
    for line in lines:
        error = _SCRIPT_ERROR.match(line.strip())
        if error:
            problem = ImportProblem(error["message"], _failing_line(lines))
            return ImportReport(ok=False, problems=[problem], lines_run=last_line, raw=output)
    return ImportReport(ok=True, lines_run=last_line, raw=output)


def _failing_line(lines: list[str]) -> int | None:
    """The statement that was running when ``Script Error`` appeared: the last ``#line`` marker before it (its first line)."""
    current: int | None = None
    for line in lines:
        stripped = line.strip()
        marker = _LINE_MARKER.match(stripped)
        if marker:
            current = int(marker.group(1))
        elif _SCRIPT_ERROR.match(stripped):
            return current
    return current
