"""The one tool that can start a change: it proposes, a person decides.

``propose_change`` checks the script, records it as pending and puts an approval card on the person's screen. It does not apply
anything and has no way to; the model only learns that the proposal is waiting.
"""

from __future__ import annotations

import asyncio
from typing import Any

from sagebox.agent.tools.base import AgentTool, ToolOutput, as_json, error, schema
from sagebox.changes import Change, ChangeService, InvalidProposal
from sagebox.inventory import RouterNotFound


def _refusal(change: Change) -> str:
    """Why a proposal was refused, as text the model can act on."""
    found = change.findings
    lines = ["The change was not proposed. Fix these problems and call propose_change again."]
    lines += [
        f"- {r['reason']}" + (f" (line {r['line']}: {r['command']})" if r["line"] else "") for r in found.get("refused", [])
    ]
    lines += [
        f"- line {f['line']}, column {f['column']}: {f['message']} [{f['rule']}]"
        for f in found.get("script", [])
        if f["severity"] == "error"
    ]
    router = found.get("router")
    if router and not router["ok"]:
        lines += [f"- the router's own check says: {router['message']}"]
    return "\n".join(lines)


def change_tools(service: ChangeService, chat_id: str) -> list[AgentTool]:
    async def propose_change(args: dict[str, Any]) -> str | ToolOutput:
        try:
            change = await asyncio.to_thread(
                lambda: service.propose(
                    router_ref=str(args.get("router", "")),
                    title=str(args.get("title", "")),
                    summary=str(args.get("summary", "")),
                    commands=str(args.get("script", "")),
                    source="agent",
                    session_id=chat_id,
                )
            )
        except InvalidProposal as exc:
            return error(_refusal(exc.change))
        except RouterNotFound as exc:
            return error(str(exc))
        warnings = [f"line {f['line']}: {f['message']}" for f in change.findings["script"] if f["severity"] == "warning"]
        text = as_json(
            {
                "change_id": change.id,
                "status": "pending",
                "router": change.router_title,
                "message": (
                    "The change is checked and shown to the person for approval. Nothing has been applied. Tell them it waits for "
                    "their decision; do not say it was done."
                ),
                "warnings": warnings,
                "needs_typed_confirmation": change.needs_confirmation,
            }
        )
        return ToolOutput(text, surface=("sagebox.change", {"change_id": change.id}))

    return [
        AgentTool(
            "propose_change",
            "Propose a change to a router as RouterOS commands. Nothing is applied: SageBox checks the script, shows the exact commands "
            "to the person and applies them inside Safe Mode only after they approve. Write RouterOS 7 commands, one per line, with "
            "full paths such as '/interface vlan add name=vlan30 vlan-id=30 interface=ether1'. No secrets, no reboot, reset, upgrade, "
            "import or script run. Check the script with validate_routeros first.",
            schema(
                {
                    "router": {"type": "string", "description": "Router title from list_routers"},
                    "title": {"type": "string", "description": "A short title, for example 'Add VLAN 30 on ether1'"},
                    "summary": {"type": "string", "description": "One or two sentences: what changes and why"},
                    "script": {"type": "string", "description": "The RouterOS commands, one per line"},
                },
                ["router", "title", "script"],
            ),
            propose_change,
            read_only=False,
        )
    ]
