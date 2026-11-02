from __future__ import annotations

import pytest

from sagebox.routeros.errors import CommandFailed
from sagebox.routeros.fake import FakeRouter
from sagebox.routeros.views import TABLES, UnknownView, menu_for_browser, table


def test_every_table_view_has_data_with_its_columns() -> None:
    router = FakeRouter()
    for spec in TABLES.values():
        result = router.read_rows(spec.menu, limit=spec.limit, tail=spec.tail)
        assert result.total > 0, spec.name
        keys = {k for row in result.rows for k in row}
        # at least half of the declared columns exist in the sample data
        assert len([c for c in spec.columns if c.key in keys]) >= len(spec.columns) // 2, spec.name


def test_where_limit_and_tail() -> None:
    router = FakeRouter()
    assert [r["name"] for r in router.read_rows("/interface", where={"type": "ether"}).rows] == ["ether1", "ether2", "ether3"]
    assert router.read_rows("/interface", limit=2).rows[1]["name"] == "ether2"
    assert router.read_rows("/interface", limit=2).truncated
    assert router.read_rows("/log", limit=2, tail=True).rows[-1]["message"].startswith("ether3 link down")
    assert router.read_rows("/interface", where={"running": False}).total == 1
    assert router.read_rows("/interface", where={"name": "nope"}).rows == []


def test_unknown_menu_fails_like_routeros() -> None:
    with pytest.raises(CommandFailed, match="bad command name"):
        FakeRouter().read_rows("/does/not/exist")


def test_info_and_traffic() -> None:
    router = FakeRouter("lab")
    info = router.info()
    assert info.identity == "lab"
    assert info.version == "7.25 (stable)"
    sample = router.monitor_traffic("ether1")
    assert sample["rx-bits-per-second"] >= 0
    with pytest.raises(CommandFailed):
        router.monitor_traffic("nope")


def test_check_script_finds_unknown_commands_only() -> None:
    router = FakeRouter()
    ok = router.check_script("# comment\n\n/interface vlan add name=v10 vlan-id=10 interface=ether1\n")
    assert ok.ok
    bad = router.check_script("/interface vlanx add name=v10\n/system identity set name=x\n")
    assert not bad.ok
    assert bad.problems[0].line == 1
    # a value error (unknown interface) is not a syntax error, so a dry run passes it, like RouterOS
    assert router.check_script("/interface vlan add name=v10 vlan-id=10 interface=nonexistent").ok


def apply(router: FakeRouter, text: str):  # type: ignore[no-untyped-def]
    router.upload_file("c.rsc", text.encode())
    shell = router.open_safe_mode()
    return shell, shell.import_script("c.rsc")


def test_safe_mode_applies_and_commits() -> None:
    router = FakeRouter()
    shell, report = apply(router, '/interface vlan add name=vlan10 vlan-id=10 interface=ether1 comment="guest"\n')
    assert report.ok
    assert router.read_rows("/interface", where={"name": "vlan10"}).total == 1
    shell.commit()
    assert router.read_rows("/interface", where={"name": "vlan10"}).total == 1


def test_safe_mode_rollback_restores_everything() -> None:
    router = FakeRouter()
    shell, report = apply(
        router, "/interface vlan add name=vlan10 vlan-id=10 interface=ether1\n/system identity set name=changed\n"
    )
    assert report.ok
    assert router.identity == "changed"
    shell.rollback()
    assert router.identity == "demo-router"
    assert router.read_rows("/interface", where={"name": "vlan10"}).total == 0
    assert router.read_rows("/interface/vlan").total == 0


def test_a_failing_statement_stops_the_import_and_keeps_the_earlier_ones_until_rollback() -> None:
    router = FakeRouter()
    shell, report = apply(
        router,
        "/interface vlan add name=a vlan-id=2 interface=ether1\n"
        "/interface vlan add name=b vlan-id=3 interface=nonexistent\n"
        "/interface vlan add name=never vlan-id=4 interface=ether1\n",
    )
    assert not report.ok
    assert report.problems[0].line == 2
    assert report.problems[0].message == "input does not match any value of interface"
    assert router.read_rows("/interface", where={"name": "a"}).total == 1
    assert router.read_rows("/interface", where={"name": "never"}).total == 0
    shell.close()
    assert router.read_rows("/interface", where={"name": "a"}).total == 0


def test_script_statements_support_continuations_and_both_command_styles() -> None:
    router = FakeRouter()
    shell, report = apply(
        router,
        "/ip/address/add address=10.9.9.1/24 \\\n   interface=ether2\n/ip address add address=10.9.8.1/24 interface=ether2\n",
    )
    assert report.ok
    assert router.read_rows("/ip/address", where={"interface": "ether2"}).total == 2
    shell.commit()


def test_files_can_be_removed() -> None:
    router = FakeRouter()
    router.upload_file("x.rsc", b"/system identity set name=y")
    router.run("/file remove x.rsc")
    assert "x.rsc" not in router.files


def test_the_demo_terminal_echoes() -> None:
    terminal = FakeRouter("lab").open_terminal()
    banner = terminal.read()
    assert banner is not None and b"[admin@lab] > " in banner
    terminal.write(b"hi\r")
    out = b""
    for _ in range(10):
        chunk = terminal.read()
        if chunk:
            out += chunk
    assert b"hi" in out
    terminal.close()
    assert terminal.closed


def test_table_lookup_and_menu_validation() -> None:
    assert table("interfaces").menu == "/interface"
    with pytest.raises(UnknownView, match="Known views"):
        table("nope")
    assert menu_for_browser("/ip/pool") == "/ip/pool"
    with pytest.raises(ValueError):
        menu_for_browser("/ip pool; /system reboot")
