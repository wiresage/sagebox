"""The demo assistant: no model, a script that drives the real tools on the demo routers.

It exists so the whole flow (reading a router, checking a script, a proposal that waits for approval) can be tried without a key or
a router. It answers a few kinds of request and falls back to a plain description of itself.
"""

from __future__ import annotations

import re

from sagebox.agent.runtime import Call, RunRequest, Say, Step, echo_script

VLAN_SCRIPT = "/interface vlan add name=vlan30 vlan-id=30 interface=ether1 comment=guests"
_ROUTER_IN_VIEW = re.compile(r'the router "([^"]+)" open')


def router_in_view(prompt: str) -> str:
    """The router the person has open, from the context line the chat service puts in front of the message."""
    found = _ROUTER_IN_VIEW.search(prompt)
    return found.group(1) if found else "demo-edge"


def traffic_view(router: str) -> dict[str, object]:
    """Demo 1: a live chart per interface. The view holds no data; the charts read the router."""
    charts = [
        {
            "id": f"chart-{name}",
            "component": "LineChart",
            "title": name,
            "source": {"feed": "interface-traffic", "router": router, "interface": name},
        }
        for name in ("ether1", "ether2")
    ]
    return {
        "title": f"Traffic on {router}",
        "components": [
            {"id": "root", "component": "Column", "children": ["heading", *[c["id"] for c in charts]]},
            {"id": "heading", "component": "Text", "text": f"Live traffic on {router}", "variant": "h3"},
            *charts,
        ],
    }


def vlan_form(router: str) -> dict[str, object]:
    """Demo 2: a form whose button proposes a change. It is a typed action, so the form can only ever propose a VLAN."""
    return {
        "title": "Add a VLAN",
        "components": [
            {"id": "root", "component": "Card", "title": "Add a VLAN", "child": "form"},
            {"id": "form", "component": "Column", "children": ["name", "vid", "iface", "comment", "go"]},
            {"id": "name", "component": "TextField", "label": "Name", "value": {"path": "/form/name"}},
            {"id": "vid", "component": "TextField", "label": "VLAN ID", "value": {"path": "/form/vid"}, "variant": "number"},
            {
                "id": "iface",
                "component": "SelectField",
                "label": "Interface",
                "value": {"path": "/form/iface"},
                "options": [{"label": name, "value": name} for name in ("ether1", "ether2", "ether3")],
            },
            {"id": "comment", "component": "TextField", "label": "Comment", "value": {"path": "/form/comment"}},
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
                            "router": router,
                            "name": {"path": "/form/name"},
                            "vlan_id": {"path": "/form/vid"},
                            "interface": {"path": "/form/iface"},
                            "comment": {"path": "/form/comment"},
                        },
                    }
                },
            },
        ],
        "data": {"form": {"name": "vlan30", "vid": "30", "iface": "ether1", "comment": "guests"}},
    }


def demo_script(request: RunRequest) -> list[Step]:
    text = request.prompt.lower()
    names = {tool.name for tool in request.tools}
    router = router_in_view(request.prompt)
    if any(word in text for word in ("chart", "traffic", "graph")) and "render_ui" in names:
        return [
            Say(f"Here is the live traffic of two interfaces on {router}."),
            Call("render_ui", traffic_view(router)),
            Say("The chart reads the router every two seconds; the view itself holds no data."),
        ]
    if "form" in text and "render_ui" in names:
        return [
            Say("I will show a form. Pressing its button only proposes the change; you still approve it."),
            Call("render_ui", vlan_form(router)),
        ]
    if "vlan" in text and "propose_change" in names:
        return [
            Say(f"I will look at the interfaces of {router} first, check the commands, and then propose the VLAN."),
            Call("read_menu", {"router": router, "menu": "/interface", "limit": 20}),
            Call("validate_routeros", {"script": VLAN_SCRIPT}),
            Call(
                "propose_change",
                {
                    "router": router,
                    "title": "Add VLAN 30 on ether1",
                    "summary": "A VLAN for guest traffic on ether1. It adds one interface and changes nothing else.",
                    "script": VLAN_SCRIPT,
                },
            ),
            Say("The change is checked and waits for your approval on the card. Nothing has been applied yet."),
        ]
    if any(word in text for word in ("state", "status", "overview", "health")) and "get_router_info" in names:
        return [
            Say(f"Here is what {router} reports."),
            Call("get_router_info", {"router": router}),
            Say("Ask for a chart of its traffic, a form to add a VLAN, or just a VLAN, to see the rest of the demo."),
        ]
    return echo_script(request)
