"""The tool that shows a view: a chart, a table or a form drawn from the catalog, instead of a paragraph of text.

``render_ui`` checks the view against the catalog and hands it to the person's screen as an event; the model only learns that it was
shown. A form's button can only name one of the typed actions, and what it proposes still waits for a person's approval.
"""

from __future__ import annotations

from typing import Any

from sagebox.agent.tools.base import AgentTool, ToolOutput, error, schema
from sagebox.genui import actions
from sagebox.genui.catalog import DESCRIPTION
from sagebox.genui.validate import InvalidView, build_view

_EXAMPLE = (
    'Example, a live chart: title "Traffic of ether1", components [{"id":"root","component":"Column","children":["chart"]},'
    '{"id":"chart","component":"LineChart","title":"ether1","source":{"feed":"interface-traffic","router":"demo-edge","interface":"ether1"}}]. '
    'Example, a form: components [{"id":"root","component":"Card","title":"Add a VLAN","child":"form"},'
    '{"id":"form","component":"Column","children":["vid","go"]},'
    '{"id":"vid","component":"TextField","label":"VLAN ID","value":{"path":"/form/vid"},"variant":"number"},'
    '{"id":"go-label","component":"Text","text":"Propose the change"},'
    '{"id":"go","component":"Button","variant":"primary","child":"go-label","action":{"event":{"name":"routeros.add_vlan",'
    '"context":{"router":"demo-edge","name":"vlan30","vlan_id":{"path":"/form/vid"},"interface":"ether1"}}}}] with data {"form":{"vid":"30"}}.'
    ' Example, an editable table in a modal that opens at once: components [{"id":"root","component":"Modal","label":"Open the addresses",'
    '"title":"IP addresses on demo-edge","open":true,"child":"t"},'
    '{"id":"t","component":"DataTable","editable":true,"source":{"feed":"table","router":"demo-edge","table":"ip-addresses"}}].'
)


def ui_tools() -> list[AgentTool]:
    async def render_ui(args: dict[str, Any]) -> str | ToolOutput:
        try:
            view = build_view(str(args.get("title", "")), args.get("components"), args.get("data"))
        except InvalidView as exc:
            return error(
                "The view was not shown. Fix these problems and call render_ui again:\n"
                + "\n".join(f"- {p}" for p in exc.problems)
            )
        text = f"The view '{view.title}' is on the person's screen. Say in a sentence what it shows; do not repeat its contents."
        return ToolOutput(
            text, surface=("sagebox.ui", {"title": view.title, "surface_id": view.surface_id, "messages": view.messages})
        )

    return [
        AgentTool(
            "render_ui",
            "Draw a view on the person's screen: a live traffic chart, a table of a router's rows that they can edit, the properties of one object, a form, all of it optionally in a modal. "
            "Give a title, the flat list of components, and optionally the data model they bind to.\n"
            + DESCRIPTION
            + "\nActions a Button may name:\n"
            + actions.describe()
            + "\n"
            + _EXAMPLE,
            schema(
                {
                    "title": {"type": "string", "description": "A short title for the view"},
                    "components": {
                        "type": "array",
                        "items": {"type": "object"},
                        "description": "The flat component list; one has id 'root'",
                    },
                    "data": {
                        "type": "object",
                        "description": "Optional data model for {path} bindings, for example {'form': {'vid': '30'}}",
                    },
                },
                ["title", "components"],
            ),
            render_ui,
        )
    ]
