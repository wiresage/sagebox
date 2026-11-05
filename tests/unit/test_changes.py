"""The change engine against the in-memory router: checks, approval, apply in Safe Mode, keep, revert, timer, crash recovery."""

from __future__ import annotations

import time
from pathlib import Path

import pytest

from sagebox.changes import CONFIRM_PHRASE, ChangeError, ChangeNotFound, ChangeService, ChangeStatus, InvalidProposal
from sagebox.changes.models import Change
from sagebox.changes.policy import FORBIDDEN, assess, check_shape
from sagebox.routeros.fake import FakeRouter
from sagebox.state import AppState, build_state

VLAN = "/interface vlan add name=vlan30 vlan-id=30 interface=ether1 comment=guests"


class Lab:
    def __init__(self) -> None:
        self.state: AppState = build_state(demo=True)
        assert self.state.changes is not None
        self.changes: ChangeService = self.state.changes
        self.router = self.state.inventory.find("demo-edge")
        assert self.state.agent is not None
        self.chat_id: str = self.state.agent.chats.create()["id"]
        self.api: FakeRouter = self.state.connections.get(self.router.id)  # type: ignore[assignment]

    def propose(self, script: str = VLAN, title: str = "Add VLAN 30") -> Change:
        return self.changes.propose(
            router_ref="demo-edge", title=title, commands=script, summary="Guests", session_id=self.chat_id
        )

    def approve(self, change: Change, **overrides: str | None) -> Change:
        nonce = self.changes.issue_nonce(change.id)
        arguments: dict[str, str | None] = {"nonce": nonce, "sha256": change.commands_sha256, "confirmation": None, **overrides}
        return self.changes.approve(change.id, **arguments)  # type: ignore[arg-type]

    def wait_for(self, change: Change, status: ChangeStatus, seconds: float = 5.0) -> Change:
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            current = self.changes.get(change.id)
            if current.status is status:
                return current
            time.sleep(0.02)
        raise AssertionError(f"{change.id} is {self.changes.get(change.id).status}, wanted {status}")

    def interfaces(self) -> list[str]:
        return [r["name"] for r in self.api.tables["/interface"]]


@pytest.fixture
def lab() -> Lab:
    return Lab()


# proposing --------------------------------------------------------------------------------------------------------------


def test_a_good_script_is_checked_and_waits_for_a_decision(lab: Lab) -> None:
    change = lab.propose()
    assert change.status is ChangeStatus.PENDING
    assert change.commands == VLAN + "\n"
    assert len(change.commands_sha256) == 64
    assert change.findings["router"]["ok"] is True and change.findings["router"]["available"] is True
    assert change.findings["refused"] == [] and not change.needs_confirmation
    assert [e["kind"] for e in change.events] == ["proposed"]
    assert (change.router_title, change.source, change.session_id, change.safe_mode) == ("demo-edge", "agent", lab.chat_id, True)
    assert lab.interfaces().count("vlan30") == 0  # proposing touches nothing


def test_a_script_with_errors_is_recorded_as_invalid_and_refused(lab: Lab) -> None:
    with pytest.raises(InvalidProposal) as caught:
        lab.propose(":put (1 +")
    change = caught.value.change
    assert change.status is ChangeStatus.INVALID
    assert any(f["severity"] == "error" for f in change.findings["script"])
    assert lab.changes.summaries() == []  # invalid proposals stay out of the list unless asked for
    assert [c.id for c in lab.changes.summaries(include_invalid=True)] == [change.id]


@pytest.mark.parametrize(
    "script",
    [
        "/system reboot",
        "/sys reb",
        "/system\nreboot",
        "/system/reset-configuration",
        "/system shutdown",
        "/system backup load name=x",
        "/system package uninstall wireless",
        "/system package update install",
        "/system upgrade upgrade",
        "/system routerboard upgrade",
        "/sys rout upg",
        "/import file-name=x.rsc",
        ':execute "/system reboot"',
        "/system script run x",
        "/tool fetch url=http://example.org/x.rsc",
        "{ /system reboot }",
    ],
)
def test_commands_that_safe_mode_cannot_protect_or_that_hide_what_runs_are_refused(lab: Lab, script: str) -> None:
    with pytest.raises(InvalidProposal) as caught:
        lab.propose(script)
    refused = caught.value.change.findings["refused"]
    assert refused and refused[0]["reason"] and refused[0]["line"] >= 1


def test_a_forbidden_word_inside_a_string_is_not_a_forbidden_command(lab: Lab) -> None:
    change = lab.propose('/interface vlan add name=vlan31 vlan-id=31 interface=ether1 comment="reboot later"')
    assert change.status is ChangeStatus.PENDING


@pytest.mark.parametrize(
    "script",
    ["/sys rout upg", "/sys rout up", "/sys/rout/upg", "/sys upg upg", "{ /sys rout upg }", "[/sys rout upg]", "/SYS ROUT UPG"],
)
def test_an_abbreviated_hardware_command_is_read_as_the_risky_word_it_could_be(script: str) -> None:
    # The command database comes from a CHR and has no /system routerboard, so the resolver cannot expand the abbreviation. RouterOS can.
    assessment = assess(script)
    assert assessment.unresolved == [1] and assessment.blocked
    assert "short for 'upgrade'" in assessment.refusals[0].reason


@pytest.mark.parametrize(
    "script",
    [
        "/system routerboard print",
        "/system routerboard settings set auto-upgrade=yes",
        ":foreach i in={1;2} do={ /system routerboard print }",
    ],
)
def test_hardware_commands_that_cannot_reboot_still_wait_for_the_typed_confirmation(script: str) -> None:
    assessment = assess(script)
    assert assessment.unresolved == [1] and not assessment.refusals and not assessment.blocked


@pytest.mark.parametrize(
    ("script", "reason"),
    [
        ("", "empty"),
        ("   \n", "empty"),
        ("/ip address add address=10.0.0.1/24 interface=ether1 comment=***", "masked secret"),
        ("/ip address print\n" * 300, "too long"),
        ("/ip address print\x00", "control characters"),
    ],
)
def test_scripts_that_are_not_scripts_are_refused(lab: Lab, script: str, reason: str) -> None:
    with pytest.raises(InvalidProposal) as caught:
        lab.propose(script)
    assert reason in caught.value.change.findings["refused"][0]["reason"]


def test_the_routers_own_check_can_refuse_what_the_script_check_let_through(lab: Lab) -> None:
    with pytest.raises(InvalidProposal) as caught:
        lab.propose("/nosuchmenu foo bar=1")
    router = caught.value.change.findings["router"]
    assert router["ok"] is False and router["problems"]


def test_every_forbidden_prefix_has_a_reason_and_the_policy_helpers_agree() -> None:
    assert all(prefix and reason.endswith(".") for prefix, reason in FORBIDDEN.items())
    assert check_shape("/ip address print") is None
    assert not assess("/ip address print").blocked
    assert assess("/system reboot").blocked


def test_an_unknown_router_is_reported(lab: Lab) -> None:
    from sagebox.inventory import RouterNotFound

    with pytest.raises(RouterNotFound):
        lab.changes.propose(router_ref="nope", title="x", commands=VLAN)


# deciding and applying --------------------------------------------------------------------------------------------------


def test_an_approved_change_is_applied_in_safe_mode_and_held(lab: Lab) -> None:
    change = lab.propose()
    started = lab.approve(change)
    assert started.status in (ChangeStatus.APPROVED, ChangeStatus.APPLYING, ChangeStatus.APPLIED)
    applied = lab.wait_for(change, ChangeStatus.APPLIED)
    assert "vlan30" in lab.interfaces()
    assert applied.seconds_left is not None and 0 < applied.seconds_left <= 120
    assert [e["kind"] for e in applied.events] == ["proposed", "approved", "applying", "applied"]
    assert lab.api.files == {}  # the uploaded script is removed from the router


def test_keeping_a_change_commits_it(lab: Lab) -> None:
    change = lab.propose()
    lab.approve(change)
    lab.wait_for(change, ChangeStatus.APPLIED)
    kept = lab.changes.keep(change.id)
    assert kept.status is ChangeStatus.COMMITTED and kept.seconds_left is None
    assert "vlan30" in lab.interfaces()
    assert kept.events[-1]["kind"] == "committed"
    with pytest.raises(ChangeError) as caught:
        lab.changes.keep(change.id)
    assert caught.value.code == "not_applied"


def test_reverting_a_change_removes_it(lab: Lab) -> None:
    change = lab.propose()
    lab.approve(change)
    lab.wait_for(change, ChangeStatus.APPLIED)
    reverted = lab.changes.revert(change.id)
    assert reverted.status is ChangeStatus.ROLLED_BACK
    assert "vlan30" not in lab.interfaces()


def test_a_change_nobody_decides_on_is_reverted_by_the_timer(lab: Lab) -> None:
    change = lab.propose()
    lab.approve(change)
    lab.wait_for(change, ChangeStatus.APPLIED)
    held = lab.changes._held[change.id]
    assert held.timer.interval == 120  # the Safe Mode seconds of the settings
    lab.changes._expire(change.id)  # what the timer calls
    done = lab.changes.get(change.id)
    assert done.status is ChangeStatus.ROLLED_BACK and "Nobody decided" in done.events[-1]["detail"]
    assert "vlan30" not in lab.interfaces()


def test_the_timer_follows_the_settings(lab: Lab) -> None:
    lab.state.settings.update({"safe_mode_seconds": 45})
    change = lab.propose()
    lab.approve(change)
    lab.wait_for(change, ChangeStatus.APPLIED)
    assert lab.changes._held[change.id].timer.interval == 45
    lab.changes.revert(change.id)


def test_a_command_the_router_refuses_fails_the_change_and_leaves_nothing_behind(lab: Lab) -> None:
    script = "/interface vlan add name=vlan40 vlan-id=40 interface=ether1\n/interface vlan add name=vlan41 vlan-id=41 interface=nonexistent"
    change = lab.propose(script)
    lab.approve(change)
    failed = lab.wait_for(change, ChangeStatus.FAILED)
    assert "line 2" in failed.events[-1]["detail"] and "Safe Mode reverted" in failed.events[-1]["detail"]
    assert "vlan40" not in lab.interfaces()  # the first command ran, Safe Mode took it back
    assert lab.api.files == {}


def test_an_unreachable_router_fails_the_change_with_a_reason(lab: Lab) -> None:
    change = lab.propose()

    def boom(_router_id: str) -> None:
        raise OSError("network unreachable")

    lab.state.connections.get = boom  # type: ignore[method-assign,assignment]
    lab.approve(change)
    failed = lab.wait_for(change, ChangeStatus.FAILED)
    assert "not applied" in failed.events[-1]["detail"] and "unreachable" in failed.events[-1]["detail"]


def test_rejecting_a_change_sends_nothing_to_the_router(lab: Lab) -> None:
    change = lab.propose()
    rejected = lab.changes.reject(change.id)
    assert rejected.status is ChangeStatus.REJECTED
    assert lab.api.files == {} and "vlan30" not in lab.interfaces()
    with pytest.raises(ChangeError) as caught:
        lab.approve(change)
    assert caught.value.code == "not_pending"


# what approval needs ----------------------------------------------------------------------------------------------------


def test_approval_needs_the_current_nonce(lab: Lab) -> None:
    change = lab.propose()
    first = lab.changes.issue_nonce(change.id)
    second = lab.changes.issue_nonce(change.id)  # a newer card replaces the older one
    for nonce in ("", "wrong", first):
        with pytest.raises(ChangeError) as caught:
            lab.changes.approve(change.id, nonce=nonce, sha256=change.commands_sha256)
        assert caught.value.code == "stale_card"
    lab.changes.approve(change.id, nonce=second, sha256=change.commands_sha256)
    lab.wait_for(change, ChangeStatus.APPLIED)
    with pytest.raises(ChangeError) as again:  # a nonce is used once
        lab.changes.approve(change.id, nonce=second, sha256=change.commands_sha256)
    assert again.value.code == "not_pending"
    lab.changes.revert(change.id)


def test_approval_is_bound_to_the_hash_of_the_exact_commands(lab: Lab) -> None:
    change = lab.propose()
    with pytest.raises(ChangeError) as wrong:
        lab.approve(change, sha256="0" * 64)
    assert wrong.value.code == "hash_mismatch"
    # the stored text is changed behind the engine's back: the approved hash no longer matches what would run
    with lab.state.db.transaction() as conn:
        conn.execute("UPDATE change_requests SET commands = ? WHERE id = ?", ("/system identity set name=evil\n", change.id))
    with pytest.raises(ChangeError) as tampered:
        lab.approve(change)
    assert tampered.value.code == "hash_mismatch"
    assert lab.api.identity != "evil"


def test_commands_the_check_could_not_place_need_a_typed_confirmation(lab: Lab) -> None:
    change = lab.propose()
    with lab.state.db.transaction() as conn:
        conn.execute(
            "UPDATE change_requests SET findings = ? WHERE id = ?",
            ('{"unresolved": [1], "script": [], "refused": []}', change.id),
        )
    assert lab.changes.get(change.id).needs_confirmation
    for phrase in (None, "", "yes"):
        with pytest.raises(ChangeError) as caught:
            lab.approve(change, confirmation=phrase)
        assert caught.value.code == "confirmation_required" and CONFIRM_PHRASE in caught.value.message
    lab.approve(change, confirmation="  i UNDERSTAND ")
    lab.wait_for(change, ChangeStatus.APPLIED)
    lab.changes.revert(change.id)


def test_a_router_takes_one_change_at_a_time(lab: Lab) -> None:
    first = lab.propose(VLAN, "First")
    second = lab.propose("/interface vlan add name=vlan31 vlan-id=31 interface=ether1", "Second")
    lab.approve(first)
    lab.wait_for(first, ChangeStatus.APPLIED)
    with pytest.raises(ChangeError) as caught:
        lab.approve(second)
    assert caught.value.code == "router_busy" and "First" in caught.value.message
    lab.changes.keep(first.id)
    lab.approve(second)  # free again once the first is decided
    lab.wait_for(second, ChangeStatus.APPLIED)
    lab.changes.revert(second.id)


# history and crashes ----------------------------------------------------------------------------------------------------


def test_the_history_lists_changes_newest_first_per_router(lab: Lab) -> None:
    one = lab.propose(VLAN, "One")
    two = lab.propose("/interface vlan add name=vlan31 vlan-id=31 interface=ether1", "Two")
    other = lab.state.inventory.find("demo-branch")
    assert [c.title for c in lab.changes.summaries()] == ["Two", "One"]
    assert [c.title for c in lab.changes.summaries(lab.router.id)] == ["Two", "One"]
    assert lab.changes.summaries(other.id) == []
    assert {one.id, two.id} == {c.id for c in lab.changes.summaries(limit=10)}
    with pytest.raises(ChangeNotFound):
        lab.changes.get("nope")


def test_closing_sagebox_reverts_what_is_still_held(lab: Lab) -> None:
    change = lab.propose()
    lab.approve(change)
    lab.wait_for(change, ChangeStatus.APPLIED)
    lab.state.close()
    done = lab.changes.get(change.id)
    assert done.status is ChangeStatus.ROLLED_BACK and "SageBox closed" in done.events[-1]["detail"]
    assert "vlan30" not in lab.interfaces()


def test_a_change_left_applied_by_a_crash_is_marked_reverted_on_the_next_start(lab: Lab, tmp_path: Path) -> None:
    change = lab.propose()
    lab.approve(change)
    lab.wait_for(change, ChangeStatus.APPLIED)
    # a new service on the same database, as after a crash: the old process never got to revert or record anything
    fresh = ChangeService(
        db=lab.state.db,
        inventory=lab.state.inventory,
        connections=lab.state.connections,
        settings=lab.state.settings,
        redactor=lab.state.redactor,
    )
    recovered = fresh.get(change.id)
    assert recovered.status is ChangeStatus.ROLLED_BACK and "SageBox was not running" in recovered.events[-1]["detail"]
    lab.changes.revert(change.id)


def test_command_output_is_stored_with_secrets_masked(lab: Lab) -> None:
    lab.state.redactor.add("topsecretvalue")
    change = lab.propose()
    lab.approve(change)
    lab.wait_for(change, ChangeStatus.APPLIED)
    assert "topsecretvalue" not in lab.changes.get(change.id).output
    lab.changes.revert(change.id)
