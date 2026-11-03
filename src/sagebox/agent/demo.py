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


def demo_script(request: RunRequest) -> list[Step]:
    text = request.prompt.lower()
    names = {tool.name for tool in request.tools}
    router = router_in_view(request.prompt)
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
            Say("Ask for a chart of its traffic, or for a VLAN, to see the rest of the demo."),
        ]
    return echo_script(request)
