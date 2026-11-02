"""The parsers run on text captured from real RouterOS 7.23.8 and 7.25 containers (the lab)."""

from __future__ import annotations

from sagebox.routeros.importer import (
    import_file_name,
    parse_dry_run,
    parse_run,
)

DRY_OK = (
    "#line 1\r\n# comment\r\n#line 3..5\r\n:if (1=1) do={\r\n  /interface vlan add name=sbx-ok vlan-id=995 interface=ether1\r\n}\r\n"
    "No syntax errors found in the import file\r\n"
)
DRY_BAD_COMMAND = (
    "#line 1\r\n/interface vlanx add name=sbx-y\r\nbad command name vlanx (line 1 column 12)\r\n"
    "Script Error: found 1 error(s) in import file\n"
)
DRY_BAD_PARAMETER = (
    "#line 1\r\n/interface vlan add nme=sbx-z vlan-id=996 interface=ether1\r\nbad parameter nme (line 1 column 30)\r\n"
    "Script Error: found 1 error(s) in import file\n"
)
DRY_UNBALANCED_QUOTE = (
    '#line 1..2\r\n/interface vlan add name="sbx-x vlan-id=997 interface=ether1\r\n\r\nexpected name value (line 3 column 1)\r\n'
    "Script Error: found 1 error(s) in import file\n"
)
RUN_OK = (
    "[admin@RouterA-NL] <SAFE> /import file-name=sbx-spike2.rsc verbose=yes\r\n\r#line 1\r\n"
    "/interface vlan add name=sbx-ok vlan-id=995 interface=ether1\r\n#line 2\r\n"
    '/interface vlan set [find name=sbx-ok] comment="x"\r\n\r\r\r[admin@RouterA-NL] <SAFE> '
)
RUN_FAILED = (
    "[admin@RouterA-NL] <SAFE> /import file-name=sbx-spike.rsc verbose=yes\r\n\r#line 1\r\n"
    '/interface vlan add name=sbx-spike vlan-id=999 interface=ether1 comment="sagebox spike"\r\n#line 2\r\n'
    "/ip address add address=1.2.3.4/32 interface=nonexistent\r\nScript Error: input does not match any value of interface\r\n\r\r\r"
)


def test_a_clean_dry_run() -> None:
    report = parse_dry_run(DRY_OK)
    assert report.ok
    assert report.problems == []
    assert report.summary() == "no problems"


def test_dry_run_reports_a_bad_command_name_with_its_position() -> None:
    report = parse_dry_run(DRY_BAD_COMMAND)
    assert not report.ok
    (problem,) = report.problems
    assert (problem.message, problem.line, problem.column) == ("bad command name vlanx", 1, 12)
    assert report.summary() == "line 1: bad command name vlanx"


def test_dry_run_reports_a_bad_parameter() -> None:
    (problem,) = parse_dry_run(DRY_BAD_PARAMETER).problems
    assert (problem.message, problem.line, problem.column) == ("bad parameter nme", 1, 30)


def test_dry_run_reports_a_syntax_error() -> None:
    (problem,) = parse_dry_run(DRY_UNBALANCED_QUOTE).problems
    assert problem.message == "expected name value"
    assert problem.line == 3


def test_an_unrecognised_dry_run_answer_is_a_failure() -> None:
    report = parse_dry_run("something unexpected")
    assert not report.ok
    assert report.problems[0].message == "something unexpected"
    assert not parse_dry_run("").ok


def test_a_successful_run_has_no_script_error() -> None:
    report = parse_run(RUN_OK)
    assert report.ok
    assert report.lines_run == 2


def test_a_failed_run_names_the_failing_statement() -> None:
    report = parse_run(RUN_FAILED)
    assert not report.ok
    (problem,) = report.problems
    assert problem.message == "input does not match any value of interface"
    assert problem.line == 2
    assert report.lines_run == 2


def test_a_multi_line_statement_failing_reports_its_first_line() -> None:
    output = (
        "#line 1\r\n/ip address add address=1.2.3.4/32\r\n#line 3..5\r\n:foreach x in={1;2} do={\r\n}\r\nScript Error: oops\r\n"
    )
    report = parse_run(output)
    assert report.problems[0].line == 3
    assert report.lines_run == 5


def test_import_file_names_are_safe() -> None:
    name = import_file_name("3f2b8c1e-9d4a-4b6f-8e21-aa00bb11cc22")
    assert name == "sagebox-3f2b8c1e9d4a.rsc"
    # only hex digits survive, so nothing from the id can reach the file name as a path
    assert import_file_name("../../etc/passwd") == "sagebox-ecad.rsc"
