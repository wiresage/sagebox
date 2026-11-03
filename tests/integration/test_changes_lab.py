"""The change engine against a real RouterOS CHR: dry-run check, apply in real Safe Mode, keep, revert, a failing command and a
client that vanishes mid-change. Needs the lab and ``SAGEBOX_LAB_ALLOW_WRITES=1`` (see tests/integration/conftest.py).

Everything the tests create is a bridge named ``sbxtest`` or a VLAN on a bridge that does not exist; cleanup removes them directly.
"""

from __future__ import annotations

import time
from collections.abc import Iterator

import pytest

from sagebox.changes import ChangeService, ChangeStatus
from sagebox.changes.models import Change
from sagebox.connections import ssh_factory
from sagebox.inventory import RouterCreate
from sagebox.routeros.api import RouterAPI
from sagebox.routeros.session import RouterSession
from sagebox.routeros.transport import Endpoint
from sagebox.state import AppState, build_state

pytestmark = pytest.mark.integration

BRIDGE = "/interface bridge add name=sbxtest comment=sagebox-lab-test"


class LabState:
    def __init__(self, endpoint: Endpoint) -> None:
        self.state: AppState = build_state(factory=ssh_factory)
        router = self.state.inventory.create(
            RouterCreate(
                title="lab", host=endpoint.host, port=endpoint.port, username=endpoint.username, password=endpoint.password
            )
        )
        self.state.inventory.set_host_key(router.id, endpoint.pinned_fingerprint)
        assert self.state.changes is not None
        self.changes: ChangeService = self.state.changes
        self.router = router

    @property
    def api(self) -> RouterAPI:
        return self.state.connections.get(self.router.id)

    def has_bridge(self) -> bool:
        return bool(self.api.read_rows("/interface/bridge", where={"name": "sbxtest"}).rows)

    def clean(self) -> None:
        self.api.run("/interface bridge remove [find name=sbxtest]")

    def wait_for(self, change: Change, status: ChangeStatus, seconds: float = 40.0) -> Change:
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            current = self.changes.get(change.id)
            if current.status is status:
                return current
            if current.status is ChangeStatus.FAILED and status is not ChangeStatus.FAILED:
                raise AssertionError(f"failed: {current.events[-1]['detail']}")
            time.sleep(0.2)
        raise AssertionError(f"{change.id} is {self.changes.get(change.id).status}, wanted {status}")

    def apply(self, script: str = BRIDGE, title: str = "Lab test bridge") -> Change:
        change = self.changes.propose(router_ref="lab", title=title, commands=script)
        nonce = self.changes.issue_nonce(change.id)
        self.changes.approve(change.id, nonce=nonce, sha256=change.commands_sha256)
        return change


@pytest.fixture
def lab(lab_endpoint_fixture: Endpoint, lab_writes: None) -> Iterator[LabState]:
    lab = LabState(lab_endpoint_fixture)
    lab.clean()
    yield lab
    lab.state.close()
    cleanup = RouterSession(lab_endpoint_fixture)
    try:
        cleanup.run("/interface bridge remove [find name=sbxtest]")
    finally:
        cleanup.close()


def test_the_router_checks_the_script_and_the_change_waits(lab: LabState) -> None:
    change = lab.changes.propose(router_ref="lab", title="Lab test bridge", commands=BRIDGE)
    assert change.status is ChangeStatus.PENDING
    router = change.findings["router"]
    assert router["ok"] is True and router["available"] is True
    assert not lab.has_bridge()  # a proposal touches nothing


def test_the_routers_own_check_refuses_a_bad_command_name(lab: LabState) -> None:
    from sagebox.changes import InvalidProposal

    with pytest.raises(InvalidProposal) as caught:
        lab.changes.propose(router_ref="lab", title="Typo", commands="/interface bridgex add name=sbxtest")
    assert caught.value.change.findings["router"]["problems"] or caught.value.change.findings["script"]


def test_apply_in_real_safe_mode_then_revert(lab: LabState) -> None:
    change = lab.apply()
    applied = lab.wait_for(change, ChangeStatus.APPLIED)
    assert applied.seconds_left and applied.seconds_left > 0
    assert "Script Error" not in applied.output
    assert lab.has_bridge()  # live while Safe Mode holds it
    reverted = lab.changes.revert(change.id)
    assert reverted.status is ChangeStatus.ROLLED_BACK
    time.sleep(1)
    assert not lab.has_bridge()  # RouterOS took it back
    assert not [f for f in lab.api.read_rows("/file").rows if str(f.get("name", "")).startswith("sagebox-")]


def test_apply_in_real_safe_mode_then_keep(lab: LabState) -> None:
    change = lab.apply()
    lab.wait_for(change, ChangeStatus.APPLIED)
    kept = lab.changes.keep(change.id)
    assert kept.status is ChangeStatus.COMMITTED
    time.sleep(2)
    assert lab.has_bridge()  # committed: it stays after the session is gone


def test_a_refused_command_leaves_nothing_behind(lab: LabState) -> None:
    script = BRIDGE + "\n/interface vlan add name=sbxvlan vlan-id=44 interface=doesnotexist"
    change = lab.apply(script, "Second line fails")
    failed = lab.wait_for(change, ChangeStatus.FAILED)
    assert "line 2" in failed.events[-1]["detail"]
    time.sleep(2)
    assert not lab.has_bridge()  # the first line ran, Safe Mode took it back


def test_a_client_that_vanishes_mid_change_is_reverted_by_routeros(lab: LabState) -> None:
    change = lab.apply()
    lab.wait_for(change, ChangeStatus.APPLIED)
    assert lab.has_bridge()
    held = lab.changes._held[change.id]
    held.timer.cancel()
    held.shell.close()  # the console connection ends without a commit, as it would after a crash or a lost network
    deadline = time.monotonic() + 15
    while lab.has_bridge() and time.monotonic() < deadline:
        time.sleep(0.5)
    assert not lab.has_bridge()
    # the next start of SageBox finds the change still marked applied and records what RouterOS did
    fresh = ChangeService(
        db=lab.state.db,
        inventory=lab.state.inventory,
        connections=lab.state.connections,
        settings=lab.state.settings,
        redactor=lab.state.redactor,
    )
    assert fresh.get(change.id).status is ChangeStatus.ROLLED_BACK
    lab.changes._held.pop(change.id, None)
