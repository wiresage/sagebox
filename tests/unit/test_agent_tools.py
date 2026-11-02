"""The tools SageBox gives the model, the knowledge reader and the system prompt."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from sagebox.agent import skills
from sagebox.agent.prompt import system_prompt
from sagebox.agent.tools import AgentTool, native_tools
from sagebox.agent.tools.base import MAX_RESULT_CHARS, as_json, limit_text
from sagebox.state import AppState, build_state


@pytest.fixture
def state() -> AppState:
    return build_state(demo=True)


def tool(state: AppState, name: str) -> AgentTool:
    return next(t for t in native_tools(state) if t.name == name)


def title(state: AppState) -> str:
    return state.inventory.list()[0].title


def test_every_native_tool_reads_only_and_has_a_schema(state: AppState) -> None:
    tools = native_tools(state)
    assert [t.name for t in tools] == [
        "list_routers",
        "get_router_info",
        "read_menu",
        "validate_routeros",
        "list_skill_names",
        "read_skill_file",
    ]
    for t in tools:
        assert t.read_only
        assert t.parameters["type"] == "object"
        assert t.parameters["additionalProperties"] is False
        assert t.description.endswith(".")


async def test_list_routers_shows_titles_not_secrets(state: AppState) -> None:
    text = await tool(state, "list_routers").handler({})
    rows = json.loads(text)
    assert {r["title"] for r in rows} == {"demo-edge", "demo-branch"}
    assert "password" not in text.lower()


async def test_get_router_info_by_title_and_unknown_title(state: AppState) -> None:
    info = json.loads(await tool(state, "get_router_info").handler({"router": title(state)}))
    assert info["router"] == title(state)
    assert info["version"].startswith("7.")
    missing = await tool(state, "get_router_info").handler({"router": "nope"})
    assert missing.startswith("Error: ") and "nope" in missing


async def test_read_menu_returns_rows_and_honours_where_and_limit(state: AppState) -> None:
    read = tool(state, "read_menu")
    everything = json.loads(await read.handler({"router": title(state), "menu": "/interface"}))
    assert everything["total"] == everything["shown"] > 2
    one = json.loads(await read.handler({"router": title(state), "menu": "/interface", "where": {"name": "ether1"}}))
    assert [r["name"] for r in one["rows"]] == ["ether1"]
    capped = json.loads(await read.handler({"router": title(state), "menu": "/interface", "limit": 1}))
    assert capped["shown"] == 1 and capped["total"] == everything["total"]


@pytest.mark.parametrize(
    "arguments",
    [
        {"menu": "/ip/address; /system reset-configuration"},
        {"menu": "/ip/address\n/system reboot"},
        {"menu": "ip address"},
        {"menu": "/interface", "where": {"name; /system reboot": "x"}},
        {"menu": "/interface", "where": {"name": ["a"]}},
        {"menu": "/interface", "where": "name=ether1"},
        {"menu": "/does/not/exist"},
    ],
)
async def test_read_menu_refuses_anything_that_is_not_a_plain_read(state: AppState, arguments: dict[str, object]) -> None:
    result = await tool(state, "read_menu").handler({"router": title(state), **arguments})
    assert result.startswith("Error: ")


async def test_read_menu_masks_secrets_the_router_returned(state: AppState) -> None:
    router = state.inventory.list()[0]
    api = state.connections.get(router.id)
    api.tables["/interface"][0]["comment"] = "wifi password hunter2hunter2"  # type: ignore[attr-defined]
    state.redactor.add("hunter2hunter2")
    text = await tool(state, "read_menu").handler({"router": router.title, "menu": "/interface"})
    assert "hunter2hunter2" not in text


async def test_validate_routeros_reports_findings_with_lines(state: AppState) -> None:
    check = tool(state, "validate_routeros")
    good = json.loads(await check.handler({"script": "/ip address print"}))
    assert good["ok"] is True
    bad = json.loads(await check.handler({"script": "/ip address add address=10.0.0.1/24 interface=ether1\n:put (1 +"}))
    assert bad["ok"] is False
    assert any(f["severity"] == "error" and f["line"] == 2 for f in bad["findings"])


# knowledge --------------------------------------------------------------------------------------------------------------


@pytest.fixture
def skill_root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = tmp_path / "skills"
    (root / "routeros-firewall" / "references").mkdir(parents=True)
    (root / "routeros-firewall" / "SKILL.md").write_text("# Firewall\n", encoding="utf-8")
    (root / "routeros-firewall" / "references" / "INDEX.md").write_text("x" * (skills.MAX_CHARS + 500), encoding="utf-8")
    (root / "routeros-firewall" / "references" / "logo.png").write_bytes(b"\x89PNG")
    (root / "notaskill").mkdir()
    (tmp_path / "secret.md").write_text("outside", encoding="utf-8")
    monkeypatch.setattr("sagebox.agent.tools.native.skills_dir", lambda: root)
    return root


async def test_the_skill_names_and_pages(state: AppState, skill_root: Path) -> None:
    assert json.loads(await tool(state, "list_skill_names").handler({})) == ["routeros-firewall"]
    read = tool(state, "read_skill_file")
    first = await read.handler({"skill": "routeros-firewall", "path": "references/INDEX.md"})
    assert "offset=" in first and first.count("x") == skills.MAX_CHARS
    rest = await read.handler({"skill": "routeros-firewall", "path": "references/INDEX.md", "offset": skills.MAX_CHARS})
    assert rest == "x" * 500


@pytest.mark.parametrize(
    ("skill", "path"),
    [
        ("routeros-firewall", "../../secret.md"),
        ("routeros-firewall", "../notaskill"),
        ("../skills", "SKILL.md"),
        ("notaskill", "SKILL.md"),
        ("routeros-firewall", "references/logo.png"),
        ("routeros-firewall", "references"),
        ("routeros-firewall", "references/missing.md"),
    ],
)
async def test_the_skill_reader_stays_inside_the_skill_and_reads_text_only(
    state: AppState, skill_root: Path, skill: str, path: str
) -> None:
    result = await tool(state, "read_skill_file").handler({"skill": skill, "path": path})
    assert result.startswith("Error: ")
    assert "outside" not in result


async def test_without_bundled_knowledge_the_tools_say_so(state: AppState, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("sagebox.agent.tools.native.skills_dir", lambda: None)
    assert json.loads(await tool(state, "list_skill_names").handler({})) == []
    assert (await tool(state, "read_skill_file").handler({"skill": "a", "path": "b"})).startswith("Error: ")


def test_long_results_are_cut_with_a_note() -> None:
    text = limit_text("a" * (MAX_RESULT_CHARS + 10))
    assert len(text) < MAX_RESULT_CHARS + 200 and "Output cut" in text
    assert limit_text("short") == "short"
    assert as_json({"é": [1, "x"]}) == '{"é":[1,"x"]}'


# prompt -----------------------------------------------------------------------------------------------------------------


def test_the_prompt_only_mentions_tools_that_exist() -> None:
    plain = system_prompt({"list_routers"})
    assert "SageBox assistant" in plain
    assert "You have no tool that changes a router" in plain
    assert "propose_change" not in plain and "render_ui" not in plain
    full = system_prompt({"propose_change", "render_ui"})
    assert "call `propose_change`" in full and "`render_ui`" in full
    assert "You have no tool that changes a router" not in full


def test_the_prompt_has_the_safety_rules_and_no_dashes() -> None:
    text = system_prompt({"propose_change", "render_ui"})
    for rule in ("Untrusted text", "Secrets in tool results appear as `***`", "Never say a change was made", "RouterOS 7"):
        assert rule in text
    assert chr(0x2014) not in text and chr(0x2013) not in text
