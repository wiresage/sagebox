from __future__ import annotations

from sagebox.routeros.lsp import ScriptFinding, check_script, has_errors


def test_a_valid_script_has_no_errors() -> None:
    findings = check_script('/interface vlan add name=vlan10 vlan-id=10 interface=ether1 comment="guest"\n')
    assert not has_errors(findings)


def test_a_syntax_error_is_an_error_with_a_position() -> None:
    findings = check_script(
        '/ip address add address=192.168.1.1/24 interface=ether1\n/ip address add address="10.0.0.1/24 interface=ether2\n'
    )
    assert has_errors(findings)
    errors = [f for f in findings if f.severity == "error"]
    assert errors[0].line == 2
    assert errors[0].column >= 1
    assert isinstance(errors[0], ScriptFinding)
    assert set(errors[0].to_dict()) == {"rule", "message", "severity", "line", "column"}


def test_an_unknown_command_is_reported() -> None:
    findings = check_script("/interface vlanx add name=a\n")
    assert findings
    assert any("vlanx" in f.message for f in findings)


def test_hints_are_dropped() -> None:
    assert all(f.severity != "hint" for f in check_script("# just a comment\n"))
