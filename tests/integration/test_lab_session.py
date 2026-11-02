"""RouterSession, the script check and Safe Mode against the real RouterOS lab."""

from __future__ import annotations

import time
import uuid

import pytest

from sagebox.routeros.errors import HostKeyMismatch
from sagebox.routeros.importer import import_file_name
from sagebox.routeros.session import RouterSession
from sagebox.routeros.transport import Endpoint
from sagebox.routeros.views import TABLES

pytestmark = pytest.mark.integration


def test_info(lab_session: RouterSession) -> None:
    info = lab_session.info()
    assert info.version.startswith("7.")
    assert info.identity
    assert info.total_memory > 0
    assert info.cpu_count >= 1


@pytest.mark.parametrize("name", list(TABLES))
def test_every_table_view_reads(lab_session: RouterSession, name: str) -> None:
    spec = TABLES[name]
    result = lab_session.read_rows(spec.menu, limit=spec.limit, tail=spec.tail)
    assert result.total >= len(result.rows)
    if result.rows:
        assert ".id" in result.rows[0]


def test_where_limit_and_an_empty_table(lab_session: RouterSession) -> None:
    ether1 = lab_session.read_rows("/interface", where={"name": "ether1"})
    assert ether1.total == 1
    assert ether1.rows[0]["name"] == "ether1"
    assert lab_session.read_rows("/interface", limit=1).truncated
    assert lab_session.read_rows("/ip/dhcp-server/lease", where={"address": "203.0.113.99"}).rows == []


def test_a_tricky_filter_value_cannot_break_out(lab_session: RouterSession) -> None:
    result = lab_session.read_rows("/interface", where={"name": 'x" ]; /system reboot; :put [ "'})
    assert result.rows == []
    assert lab_session.info().uptime  # the router is still up and answering


def test_traffic_sample(lab_session: RouterSession) -> None:
    sample = lab_session.monitor_traffic("ether1")
    assert "rx-bits-per-second" in sample


def test_the_router_dry_run_catches_bad_commands_and_parameters(lab_session: RouterSession) -> None:
    ok = lab_session.check_script("/interface vlan add name=sbx-dry vlan-id=990 interface=ether1\n")
    assert ok.ok, ok.raw
    bad = lab_session.check_script("/interface vlanx add name=a\n/interface vlan add nme=b\n")
    assert not bad.ok
    assert [p.line for p in bad.problems] == [1, 2]
    # nothing was created and no check file was left behind
    assert lab_session.read_rows("/interface", where={"name": "sbx-dry"}).rows == []
    leftovers = lab_session.read_rows("/file")
    assert not [r for r in leftovers.rows if str(r.get("name", "")).startswith("sagebox-check-")]


def test_a_wrong_pinned_key_is_refused(lab_endpoint_fixture: Endpoint) -> None:
    wrong = Endpoint(
        lab_endpoint_fixture.host,
        lab_endpoint_fixture.port,
        lab_endpoint_fixture.username,
        lab_endpoint_fixture.password,
        "SHA256:" + "A" * 43,
    )
    with pytest.raises(HostKeyMismatch):
        RouterSession(wrong).connect()


def _names(session: RouterSession, prefix: str) -> list[str]:
    rows = session.read_rows("/interface", where={"type": "vlan"}).rows
    return [r["name"] for r in rows if str(r["name"]).startswith(prefix)]


def _wait_until(check, seconds: float = 8.0) -> bool:  # type: ignore[no-untyped-def]
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if check():
            return True
        time.sleep(0.5)
    return check()


def test_safe_mode_applies_and_reverts(lab_session: RouterSession, lab_writes: None) -> None:
    name = f"sbx-it-{uuid.uuid4().hex[:6]}"
    file_name = import_file_name(uuid.uuid4().hex)
    script = f'/interface vlan add name={name} vlan-id=991 interface=ether1 comment="sagebox integration test"\n'
    lab_session.upload_file(file_name, script.encode())
    shell = lab_session.open_safe_mode()
    try:
        report = shell.import_script(file_name)
        assert report.ok, report.raw
        assert _names(lab_session, name) == [name]  # visible while Safe Mode holds it
    finally:
        shell.rollback()
        lab_session.remove_file(file_name)
    assert _wait_until(lambda: _names(lab_session, name) == []), "RouterOS did not revert the change"


def test_a_failing_script_stops_and_reverts(lab_session: RouterSession, lab_writes: None) -> None:
    name = f"sbx-it-{uuid.uuid4().hex[:6]}"
    file_name = import_file_name(uuid.uuid4().hex)
    script = (
        f"/interface vlan add name={name} vlan-id=992 interface=ether1\n"
        "/ip address add address=198.51.100.9/32 interface=does-not-exist\n"
        f"/interface vlan add name={name}-never vlan-id=993 interface=ether1\n"
    )
    lab_session.upload_file(file_name, script.encode())
    shell = lab_session.open_safe_mode()
    try:
        report = shell.import_script(file_name)
        assert not report.ok
        assert report.problems[0].line == 2
        assert _names(lab_session, f"{name}-never") == []
    finally:
        shell.rollback()
        lab_session.remove_file(file_name)
    assert _wait_until(lambda: _names(lab_session, name) == [])


def test_commit_keeps_the_change(lab_session: RouterSession, lab_writes: None) -> None:
    name = f"sbx-it-{uuid.uuid4().hex[:6]}"
    add = import_file_name(uuid.uuid4().hex)
    remove = import_file_name(uuid.uuid4().hex)
    lab_session.upload_file(add, f"/interface vlan add name={name} vlan-id=994 interface=ether1\n".encode())
    lab_session.upload_file(remove, f'/interface vlan remove [find name="{name}"]\n'.encode())
    try:
        shell = lab_session.open_safe_mode()
        assert shell.import_script(add).ok
        shell.commit()
        assert _wait_until(lambda: _names(lab_session, name) == [name])
    finally:
        cleanup = lab_session.open_safe_mode()
        cleanup.import_script(remove)
        cleanup.commit()
        lab_session.remove_file(add)
        lab_session.remove_file(remove)
    assert _wait_until(lambda: _names(lab_session, name) == [])


def test_terminal_shows_the_console(lab_session: RouterSession) -> None:
    terminal = lab_session.open_terminal(100, 30)
    try:
        seen = b""
        deadline = time.monotonic() + 45
        sent = False
        while time.monotonic() < deadline and b"name:" not in seen:
            chunk = terminal.read()
            if chunk is None:
                break
            seen += chunk
            if not sent and b"> " in seen:
                terminal.write(b"/system identity print\r")
                sent = True
        assert b"name:" in seen, seen[-200:]
    finally:
        terminal.close()
