"""Generated views: the catalog, the checks on what a model writes, the typed actions, the tool and the route."""

from __future__ import annotations

import copy
import importlib.util
import json
import sys
from pathlib import Path
from typing import Any

import pytest
from a2ui.core.schema.v0_9.server_to_client import CreateSurfaceMessage, UpdateComponentsMessage, UpdateDataModelMessage
from fastapi.testclient import TestClient

from sagebox.agent.runtime import Call, ScriptedRuntime
from sagebox.agent.service import build_agent_service
from sagebox.agent.tools.base import ToolOutput
from sagebox.agent.tools.ui import ui_tools
from sagebox.app import create_app
from sagebox.genui import ACTIONS, ActionNotFound, InvalidInputs, InvalidView, build_view, catalog_schema, render_action
from sagebox.genui.actions import ros_value
from sagebox.genui.catalog import CATALOG_ID, COMPONENTS, DESCRIPTION
from sagebox.security import TOKEN_HEADER
from sagebox.state import AppState, build_state

CHART = [
    {"id": "root", "component": "Column", "children": ["title", "chart"]},
    {"id": "title", "component": "Text", "text": "Traffic of ether1", "variant": "h3"},
    {
        "id": "chart",
        "component": "LineChart",
        "source": {"feed": "interface-traffic", "router": "demo-edge", "interface": "ether1"},
    },
]

FORM = [
    {"id": "root", "component": "Card", "title": "Add a VLAN", "child": "form"},
    {"id": "form", "component": "Column", "children": ["name", "vid", "iface", "go"]},
    {"id": "name", "component": "TextField", "label": "Name", "value": {"path": "/form/name"}},
    {"id": "vid", "component": "TextField", "label": "VLAN ID", "value": {"path": "/form/vid"}, "variant": "number"},
    {
        "id": "iface",
        "component": "SelectField",
        "label": "Interface",
        "value": {"path": "/form/iface"},
        "options": [{"label": "ether1", "value": "ether1"}],
    },
    {"id": "go-label", "component": "Text", "text": "Propose the change"},
    {
        "id": "go",
        "component": "Button",
        "variant": "primary",
        "child": "go-label",
        "action": {
            "event": {
                "name": "routeros.add_vlan",
                "context": {
                    "router": "demo-edge",
                    "name": {"path": "/form/name"},
                    "vlan_id": {"path": "/form/vid"},
                    "interface": {"path": "/form/iface"},
                },
            }
        },
    },
]
FORM_DATA = {"form": {"name": "vlan30", "vid": "30", "iface": "ether1"}}


# the catalog --------------------------------------------------------------------------------------------------------------


def test_the_catalog_file_is_what_the_models_produce() -> None:
    path = Path(__file__).resolve().parents[2] / "scripts" / "gen_catalog.py"
    spec = importlib.util.spec_from_file_location("gen_catalog", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules["gen_catalog"] = module
    spec.loader.exec_module(module)
    assert module.TARGET.read_text(encoding="utf-8") == module.render(), "run: uv run python scripts/gen_catalog.py"
    assert json.loads(module.render())["catalogId"] == CATALOG_ID


def test_every_component_is_described_to_the_model() -> None:
    assert sorted(COMPONENTS) == sorted(catalog_schema()["components"])
    for name in COMPONENTS:
        assert f"- {name}" in DESCRIPTION or f"{name}:" in DESCRIPTION or f" {name}." in DESCRIPTION, name
    (tool,) = ui_tools()
    for action in ACTIONS:
        assert action in tool.description


def test_no_component_has_a_property_that_could_carry_markup_or_a_link() -> None:
    forbidden = {"html", "style", "styles", "script", "url", "href", "src", "image", "icon", "function", "functionCall", "call"}
    for name, schema in catalog_schema()["components"].items():
        assert not forbidden & set(schema["properties"]), name
        assert schema["additionalProperties"] is False, name


# views that are fine --------------------------------------------------------------------------------------------------------


def test_a_chart_becomes_three_a2ui_messages_at_most_and_two_without_data() -> None:
    view = build_view("Traffic of ether1", CHART)
    assert [list(m)[1] for m in view.messages] == ["createSurface", "updateComponents"]
    created, updated = view.messages
    assert created["version"] == "v0.9" and created["createSurface"] == {"surfaceId": view.surface_id, "catalogId": CATALOG_ID}
    assert [c["id"] for c in updated["updateComponents"]["components"]] == ["root", "title", "chart"]
    chart = updated["updateComponents"]["components"][2]
    assert chart["height"] == 200 and chart["source"]["interface"] == "ether1"  # defaults are written out
    CreateSurfaceMessage.model_validate(created)  # the SDK accepts what was built
    UpdateComponentsMessage.model_validate(updated)


def test_a_form_with_data_adds_an_update_data_model_message() -> None:
    view = build_view("Add a VLAN", FORM, FORM_DATA)
    assert [list(m)[1] for m in view.messages] == ["createSurface", "updateComponents", "updateDataModel"]
    UpdateDataModelMessage.model_validate(view.messages[2])
    assert view.messages[2]["updateDataModel"] == {"surfaceId": view.surface_id, "path": "/", "value": FORM_DATA}


def test_titles_are_tidied_and_surface_ids_are_unique() -> None:
    first = build_view("  A   spaced \n title ", CHART)
    second = build_view("", CHART)
    assert first.title == "A spaced title" and second.title == "View"
    assert first.surface_id != second.surface_id


# views that are refused -----------------------------------------------------------------------------------------------------


def broken(mutate: Any) -> list[str]:
    components = copy.deepcopy(CHART)
    mutate(components)
    with pytest.raises(InvalidView) as caught:
        build_view("x", components)
    return caught.value.problems


@pytest.mark.parametrize(
    ("mutate", "expected"),
    [
        (lambda c: c[1].update({"component": "Html"}), "Html"),
        (lambda c: c[1].update({"style": "color:red"}), "style"),
        (lambda c: c[1].update({"html": "<b>x</b>"}), "html"),
        (lambda c: c[2].update({"url": "http://example.org"}), "url"),
        (lambda c: c[1].update({"text": {"call": "openUrl", "args": {"url": "http://x"}}}), "text"),
        (lambda c: c[1].update({"text": {"path": "no-slash"}}), "text"),
        (lambda c: c[1].update({"text": "x" * 4001}), "text"),
        (lambda c: c[1].update({"variant": "h1"}), "variant"),
        (lambda c: c[2]["source"].update({"feed": "anything"}), "feed"),
        (lambda c: c[2].update({"height": 5000}), "height"),
        (lambda c: c[1].update({"id": "bad id!"}), "id"),
        (lambda c: c.append({"id": "title", "component": "Divider"}), "used twice"),
        (lambda c: c.append({"id": "extra", "component": "Divider"}), "not reachable"),
        (lambda c: c[0].update({"children": ["title", "ghost"]}), "ghost"),
        (lambda c: c[0].update({"children": ["title", "chart", "title"]}), "title"),
        (lambda c: c.__setitem__(0, {**c[0], "id": "top"}), "'root'"),
    ],
)
def test_what_the_catalog_does_not_allow_is_named(mutate: Any, expected: str) -> None:
    problems = broken(mutate)
    assert any(expected in p for p in problems), problems


def test_a_loop_a_shared_child_and_a_too_deep_view_are_refused() -> None:
    loop = [{"id": "root", "component": "Column", "children": ["a"]}, {"id": "a", "component": "Column", "children": ["root"]}]
    with pytest.raises(InvalidView) as caught:
        build_view("x", loop)
    assert caught.value.problems  # 'root' has a parent, so the view has no valid shape
    deep = [{"id": "root", "component": "Column", "children": ["c1"]}]
    deep += [{"id": f"c{i}", "component": "Column", "children": [f"c{i + 1}"]} for i in range(1, 10)]
    deep.append({"id": "c10", "component": "Divider"})
    with pytest.raises(InvalidView, match="levels deep"):
        build_view("x", deep)


def test_every_problem_is_reported_not_only_the_first() -> None:
    problems = broken(
        lambda c: (c[1].update({"variant": "h1"}), c[2].update({"height": 5}), c[0].update({"children": ["title", "ghost"]}))
    )
    assert len(problems) >= 3


@pytest.mark.parametrize("components", [None, "text", [], {"id": "root"}, [1, 2], [{"id": "root"}]])
def test_a_component_list_that_is_not_one_is_refused(components: Any) -> None:
    with pytest.raises(InvalidView):
        build_view("x", components)


def test_a_view_has_at_most_eighty_components_and_the_data_is_bounded() -> None:
    many = [{"id": "root", "component": "Column", "children": [f"d{i}" for i in range(30)]}]
    many += [{"id": f"d{i}", "component": "Divider"} for i in range(80)]
    with pytest.raises(InvalidView, match="at most 80"):
        build_view("x", many)
    with pytest.raises(InvalidView, match="too large"):
        build_view("x", CHART, {"big": "x" * 25_000})
    with pytest.raises(InvalidView, match="too large"):
        build_view("x", CHART, {"a": {"b": {"c": {"d": {"e": {"f": {"g": 1}}}}}}})
    with pytest.raises(InvalidView, match="must be an object"):
        build_view("x", CHART, [1])


@pytest.mark.parametrize(
    ("context", "expected"),
    [
        (None, "needs the input 'router'"),
        ({"router": "demo-edge", "name": "v", "vlan_id": 30}, "needs the input 'interface'"),
        ({"router": "demo-edge", "name": "v", "vlan_id": 30, "interface": "ether1", "evil": "x"}, "'evil' is not an input"),
    ],
)
def test_a_button_must_give_its_action_exactly_its_inputs(context: Any, expected: str) -> None:
    form = copy.deepcopy(FORM)
    event = form[-1]["action"]["event"]
    if context is None:
        event.pop("context")
    else:
        event["context"] = context
    with pytest.raises(InvalidView) as caught:
        build_view("x", form)
    assert any(expected in p for p in caught.value.problems), caught.value.problems


def test_a_button_cannot_name_an_action_that_does_not_exist_or_call_a_function() -> None:
    form = copy.deepcopy(FORM)
    form[-1]["action"]["event"]["name"] = "routeros.reboot"
    with pytest.raises(InvalidView, match="unknown action"):
        build_view("x", form)
    form = copy.deepcopy(FORM)
    form[-1]["action"] = {"functionCall": {"call": "openUrl", "args": {"url": "http://evil.example"}}}
    with pytest.raises(InvalidView) as caught:
        build_view("x", form)
    assert caught.value.problems


# actions --------------------------------------------------------------------------------------------------------------------


def test_the_vlan_action_renders_a_fixed_template() -> None:
    inputs, rendered = render_action(
        "routeros.add_vlan",
        {"router": "demo-edge", "name": "vlan30", "vlan_id": "30", "interface": "ether1", "comment": "Guests"},
    )
    assert inputs.router == "demo-edge"
    assert rendered.script == '/interface vlan add name=vlan30 vlan-id=30 interface=ether1 comment="Guests"'
    assert rendered.title == "Add VLAN 30 on ether1" and "vlan30" in rendered.summary


def test_the_other_actions_render_their_templates() -> None:
    _, identity = render_action("routeros.set_identity", {"router": "r", "name": "core router 1"})
    assert identity.script == '/system identity set name="core router 1"'
    _, address = render_action("routeros.add_address", {"router": "r", "address": "192.168.88.1/24", "interface": "bridge1"})
    assert address.script == "/ip address add address=192.168.88.1/24 interface=bridge1"


@pytest.mark.parametrize(
    "context",
    [
        {"router": "r", "name": "v; /system reboot", "vlan_id": 30, "interface": "ether1"},
        {"router": "r", "name": "v\n/system reboot", "vlan_id": 30, "interface": "ether1"},
        {"router": "r", "name": 'v" comment="x', "vlan_id": 30, "interface": "ether1"},
        {"router": "r", "name": "v$(x)", "vlan_id": 30, "interface": "ether1"},
        {"router": "r", "name": "v30", "vlan_id": 0, "interface": "ether1"},
        {"router": "r", "name": "v30", "vlan_id": 4095, "interface": "ether1"},
        {"router": "r", "name": "v30", "vlan_id": "abc", "interface": "ether1"},
        {"router": "r", "name": "v30", "vlan_id": 30, "interface": "ether1 /x"},
        {"router": "r", "name": "v30", "vlan_id": 30, "interface": "ether1", "comment": "a\nb"},
        {"router": "r", "name": "v30", "vlan_id": 30, "interface": "ether1", "extra": 1},
        {"name": "v30", "vlan_id": 30, "interface": "ether1"},
    ],
)
def test_inputs_that_could_change_the_command_are_refused(context: dict[str, Any]) -> None:
    with pytest.raises(InvalidInputs) as caught:
        render_action("routeros.add_vlan", context)
    assert caught.value.problems


@pytest.mark.parametrize("address", ["10.0.0.1", "10.0.0.1/33", "fe80::1/64", "nope/24", "10.0.0.1/24; /x", ""])
def test_addresses_must_be_ipv4_with_a_prefix(address: str) -> None:
    with pytest.raises(InvalidInputs):
        render_action("routeros.add_address", {"router": "r", "address": address, "interface": "ether1"})


def test_comments_are_quoted_not_pasted() -> None:
    _, rendered = render_action(
        "routeros.add_vlan", {"router": "r", "name": "v30", "vlan_id": 30, "interface": "ether1", "comment": 'say "hi" $x \\'}
    )
    assert rendered.script.endswith('comment="say \\"hi\\" \\$x \\\\"')
    assert ros_value("plain-1.x") == "plain-1.x" and ros_value("with space") == '"with space"'


def test_unknown_actions_are_not_found() -> None:
    with pytest.raises(ActionNotFound, match="Known actions"):
        render_action("routeros.reboot", {})


# the tool -------------------------------------------------------------------------------------------------------------------


async def test_render_ui_hands_the_view_to_the_screen_and_tells_the_model_only_that_it_was_shown() -> None:
    (tool,) = ui_tools()
    assert tool.name == "render_ui" and tool.read_only
    result = await tool.handler({"title": "Traffic", "components": CHART})
    assert isinstance(result, ToolOutput)
    assert "Traffic" in result.text and "LineChart" not in result.text
    assert result.surface is not None and result.surface[0] == "sagebox.ui"
    assert result.surface[1]["title"] == "Traffic" and len(result.surface[1]["messages"]) == 2


async def test_render_ui_tells_the_model_what_to_fix() -> None:
    (tool,) = ui_tools()
    result = await tool.handler({"title": "x", "components": [{"id": "root", "component": "Text", "text": "hi", "style": "x"}]})
    assert isinstance(result, str) and result.startswith("Error: ") and "style" in result and "call render_ui again" in result


async def test_a_view_in_a_chat_is_streamed_and_stored_for_later() -> None:
    state = build_state(demo=True)
    runtime = ScriptedRuntime(lambda _r: [Call("render_ui", {"title": "Traffic", "components": CHART})])
    agent = build_agent_service(state, runtime=runtime)
    agent.config.set_secret("openai", "sk-test")
    agent.config.set_active("openai")
    chat = agent.chats.create()
    from sagebox.agent.events import dump

    frames = [json.loads(dump(e)) async for e in agent.chats.run(chat["id"], "show traffic")]
    view = next(f for f in frames if f["type"] == "CUSTOM")
    assert view["name"] == "sagebox.ui" and len(view["value"]["messages"]) == 2
    result = next(f for f in frames if f["type"] == "TOOL_CALL_RESULT")
    assert "createSurface" not in result["content"]  # the model did not get the view back
    stored = [m for m in agent.chats.get(chat["id"])["messages"] if m["role"] == "sagebox.ui"]
    assert len(stored) == 1 and stored[0]["payload"]["title"] == "Traffic"


# the route ------------------------------------------------------------------------------------------------------------------


@pytest.fixture
def state() -> AppState:
    return build_state(demo=True)


@pytest.fixture
def client(state: AppState) -> TestClient:
    return TestClient(create_app(state, token="t", port=8765), base_url="http://127.0.0.1:8765", headers={TOKEN_HEADER: "t"})


def test_a_button_press_proposes_a_change_that_waits_for_approval(client: TestClient, state: AppState) -> None:
    chat = client.post("/api/chats", json={}).json()["id"]
    response = client.post(
        "/api/genui/actions",
        json={
            "name": "routeros.add_vlan",
            "chat_id": chat,
            "context": {"router": "demo-edge", "name": "vlan30", "vlan_id": 30, "interface": "ether1"},
        },
    )
    assert response.status_code == 200
    change = client.get(f"/api/changes/{response.json()['change_id']}").json()
    assert change["status"] == "pending" and change["source"] == "form" and change["session_id"] == chat
    assert change["commands"] == "/interface vlan add name=vlan30 vlan-id=30 interface=ether1\n"
    api = state.connections.get(state.inventory.find("demo-edge").id)
    assert "vlan30" not in [r["name"] for r in api.read_rows("/interface").rows]  # nothing was applied


def test_the_route_explains_bad_inputs_unknown_actions_and_unknown_routers(client: TestClient) -> None:
    bad = client.post(
        "/api/genui/actions",
        json={
            "name": "routeros.add_vlan",
            "context": {"router": "demo-edge", "name": "x y", "vlan_id": 99999, "interface": "ether1"},
        },
    )
    assert bad.status_code == 422 and bad.json()["code"] == "invalid_action_inputs"
    assert {p["field"] for p in bad.json()["problems"]} == {"name", "vlan_id"}
    assert client.post("/api/genui/actions", json={"name": "routeros.reboot", "context": {}}).status_code == 404
    unknown = client.post(
        "/api/genui/actions", json={"name": "routeros.set_identity", "context": {"router": "nope", "name": "x"}}
    )
    assert unknown.status_code == 404 and unknown.json()["code"] == "router_not_found"


def test_a_change_the_checks_refuse_is_reported_as_refused(
    client: TestClient, state: AppState, monkeypatch: pytest.MonkeyPatch
) -> None:
    from sagebox.changes import InvalidProposal

    assert state.changes is not None
    with pytest.raises(InvalidProposal) as caught:
        state.changes.propose(router_ref="demo-edge", title="x", commands="/system reboot")

    def refuse(**_kwargs: Any) -> None:
        raise caught.value

    monkeypatch.setattr(state.changes, "propose", refuse)
    response = client.post(
        "/api/genui/actions",
        json={"name": "routeros.set_identity", "context": {"router": "demo-edge", "name": "core"}},
    )
    assert response.status_code == 422 and response.json()["code"] == "change_refused"
    assert "reboot" in response.json()["message"].lower()


# editable tables and modals -----------------------------------------------------------------------------------------------


EDITABLE_IN_A_MODAL = [
    {
        "id": "root",
        "component": "Modal",
        "label": "Interfaces",
        "title": "Interfaces on demo-edge",
        "open": True,
        "child": "table",
    },
    {
        "id": "table",
        "component": "DataTable",
        "editable": True,
        "source": {"feed": "table", "router": "demo-edge", "table": "ip-addresses"},
    },
]


def test_a_modal_holds_any_component_and_an_editable_table_needs_a_live_editable_source() -> None:
    view = build_view("Addresses", EDITABLE_IN_A_MODAL)
    assert view.messages[1]["updateComponents"]["components"][0]["open"] is True
    assert "Modal" in COMPONENTS and "Modal:" in DESCRIPTION and "editable" in DESCRIPTION

    def problems(table: dict[str, Any]) -> list[str]:
        with pytest.raises(InvalidView) as caught:
            build_view("x", [{"id": "root", "component": "DataTable", "editable": True, **table}])
        return caught.value.problems

    assert "needs a live source" in problems({"columns": ["a"], "rows": [["b"]]})[0]
    assert "cannot be edited" in problems({"source": {"feed": "table", "router": "demo-edge", "table": "logs"}})[0]
    with pytest.raises(InvalidView, match="not in the list"):
        build_view("x", [{"id": "root", "component": "Modal", "label": "Open", "child": "nothing"}])


def test_a_button_cannot_borrow_the_table_edit_action() -> None:
    button = [
        {
            "id": "root",
            "component": "Button",
            "child": "t",
            "action": {"event": {"name": "routeros.edit_row", "context": {"router": "x"}}},
        },
        {"id": "t", "component": "Text", "text": "Remove"},
    ]
    with pytest.raises(InvalidView, match="unknown action"):
        build_view("x", button)
    assert "routeros.edit_row" not in ACTIONS


def test_the_table_edit_action_renders_a_template_and_names_the_row() -> None:
    _inputs, rendered = render_action(
        "routeros.edit_row",
        {
            "router": "demo-edge",
            "table": "ip-addresses",
            "op": "set",
            "id": "*2",
            "values": {"comment": "uplink"},
            "label": "10.0.0.1/24 on ether1",
        },
    )
    assert rendered.script == '/ip address set *2 comment="uplink"'
    assert rendered.title == "Change 10.0.0.1/24 on ether1 in IP addresses" and "comment" in rendered.summary
    for bad in (
        {"router": "demo-edge", "table": "ip-addresses", "op": "set", "id": "*2; x", "values": {"comment": "x"}},
        {"router": "demo-edge", "table": "ip-addresses", "op": "explode", "id": "*2"},
        {"router": "demo-edge", "table": "nope", "op": "remove", "id": "*2"},
        {"router": "demo-edge", "table": "ip-addresses", "op": "remove", "id": "*2", "extra": 1},
    ):
        with pytest.raises(InvalidInputs):
            render_action("routeros.edit_row", bad)


def test_an_edit_from_a_table_becomes_a_change_that_waits_for_approval(client: TestClient) -> None:
    ask = {
        "name": "routeros.edit_row",
        "context": {
            "router": "demo-edge",
            "table": "ip-addresses",
            "op": "add",
            "values": {"address": "10.9.9.1/24", "interface": "ether1"},
        },
    }
    response = client.post("/api/genui/actions", json=ask)
    assert response.status_code == 200
    change = client.get(f"/api/changes/{response.json()['change_id']}").json()
    assert change["status"] == "pending" and change["commands"] == "/ip address add address=10.9.9.1/24 interface=ether1\n"
    refused = client.post("/api/genui/actions", json={**ask, "context": {**ask["context"], "values": {"address": "nope"}}})
    assert refused.status_code == 422 and refused.json()["code"] == "invalid_action_inputs"


def test_details_shows_one_objects_properties_and_takes_nothing_else() -> None:
    items = [{"label": "MTU", "value": 1500}, {"label": "Running", "value": True}, {"label": "Comment", "value": {"path": "/c"}}]
    view = build_view("ether1", [{"id": "root", "component": "Details", "title": "ether1", "items": items}], {"c": "uplink"})
    assert view.messages[1]["updateComponents"]["components"][0]["items"] == items
    for bad in (
        {"items": []},
        {"items": [{"label": "x", "value": "y", "style": "color:red"}]},
        {"items": [{"label": "x", "value": {"call": "openUrl"}}]},
        {"items": [{"label": "x", "value": ["y"]}]},
        {"items": [{"label": "x", "value": "y"}] * 61},
    ):
        with pytest.raises(InvalidView):
            build_view("x", [{"id": "root", "component": "Details", **bad}])
