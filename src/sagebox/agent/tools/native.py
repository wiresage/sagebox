"""The tools SageBox defines itself. All are read only; the one that touches a router only reads.

``read_menu`` is the structured read: any RouterOS menu as JSON, through SageBox's own SSH session (host key pinned), with the
same redaction as everything else the model sees. The router tools of mikrotik-mcp come in through ``mcp_bridge``.
"""

from __future__ import annotations

import asyncio
from typing import Any

from sagebox.agent.skills import list_skills, read_skill_file, skills_dir
from sagebox.agent.tools.base import AgentTool, as_json, error, limit_text, schema
from sagebox.inventory import RouterNotFound
from sagebox.routeros.errors import RouterOSError
from sagebox.routeros.lsp import check_script
from sagebox.routeros.quoting import valid_menu_path, valid_property
from sagebox.secrets.redaction import redact_data
from sagebox.state import AppState

_MAX_ROWS = 200


def _where(raw: Any) -> dict[str, str | int | bool] | None:
    if raw in (None, {}):
        return None
    if not isinstance(raw, dict):
        raise ValueError('\'where\' must be an object of property names and values, for example {"interface": "ether1"}.')
    clean: dict[str, str | int | bool] = {}
    for key, value in raw.items():
        if key != ".id":
            valid_property(str(key))
        if not isinstance(value, (str, int, bool)):
            raise ValueError(f"The value of {key!r} must be text, a number or true or false.")
        clean[str(key)] = value
    return clean


def native_tools(state: AppState) -> list[AgentTool]:
    async def api_for(router_ref: str) -> tuple[Any, Any]:
        router = state.inventory.find(str(router_ref))
        api = await asyncio.to_thread(state.connections.get, router.id)
        return router, api

    async def list_routers(_args: dict[str, Any]) -> str:
        rows = [
            {
                "title": r.title,
                "host": r.host,
                "region": r.region,
                "tags": r.tags,
                "connected": state.connections.is_connected(r.id),
            }
            for r in state.inventory.list()
        ]
        return as_json(rows)

    async def get_router_info(args: dict[str, Any]) -> str:
        try:
            router, api = await api_for(args.get("router", ""))
            return as_json({"router": router.title, **(await asyncio.to_thread(api.info)).to_dict()})
        except (RouterNotFound, RouterOSError) as exc:
            return error(str(exc))

    async def read_menu(args: dict[str, Any]) -> str:
        try:
            menu = valid_menu_path(str(args.get("menu", "")))
            where = _where(args.get("where"))
            limit = max(1, min(int(args.get("limit", 100)), _MAX_ROWS))
            router, api = await api_for(args.get("router", ""))
            result = await asyncio.to_thread(lambda: api.read_rows(menu, where=where, limit=limit))
        except (RouterNotFound, RouterOSError, ValueError) as exc:
            return error(str(exc))
        rows = redact_data(result.rows, state.redactor.secrets)
        return limit_text(
            as_json({"router": router.title, "menu": menu, "total": result.total, "shown": len(rows), "rows": rows})
        )

    async def validate_routeros(args: dict[str, Any]) -> str:
        script = str(args.get("script", ""))
        findings = await asyncio.to_thread(check_script, script)
        errors = [f for f in findings if f.severity == "error"]
        return as_json({"ok": not errors, "findings": [f.to_dict() for f in findings]})

    async def read_skill(args: dict[str, Any]) -> str:
        root = skills_dir()
        if root is None:
            return error("The RouterOS knowledge is not installed in this build.")
        try:
            return limit_text(
                read_skill_file(root, str(args.get("skill", "")), str(args.get("path", "")), int(args.get("offset", 0))), 45_000
            )
        except (ValueError, OSError) as exc:
            return error(str(exc))

    async def list_skill_names(_args: dict[str, Any]) -> str:
        root = skills_dir()
        return as_json(list_skills(root) if root else [])

    tools = [
        AgentTool(
            "list_routers",
            "List the routers saved in SageBox: title, address, region, tags, and whether a session is open. Use the title as the 'router' argument of other tools.",
            schema({}),
            list_routers,
        ),
        AgentTool(
            "get_router_info",
            "Identity, RouterOS version, board, uptime, CPU load, memory and disk of a router.",
            schema({"router": {"type": "string", "description": "Router title from list_routers"}}, ["router"]),
            get_router_info,
        ),
        AgentTool(
            "read_menu",
            "Read any RouterOS menu of a router as JSON, for example /ip/address, /interface, /ip/firewall/filter, /log, /ip/dhcp-server/lease. "
            'Read only. Use \'where\' for equality filters on property names, for example {"interface": "ether1"}. Secrets are masked.',
            schema(
                {
                    "router": {"type": "string", "description": "Router title from list_routers"},
                    "menu": {
                        "type": "string",
                        "description": "Menu path with slashes, lower case, for example /ip/firewall/filter",
                    },
                    "where": {"type": "object", "description": "Equality filters: property name to value"},
                    "limit": {
                        "type": "integer",
                        "description": f"Maximum rows, at most {_MAX_ROWS}. Default 100. For /log the newest rows are not guaranteed; filter instead.",
                    },
                },
                ["router", "menu"],
            ),
            read_menu,
        ),
        AgentTool(
            "validate_routeros",
            "Check a RouterOS script without running it: syntax, unknown menus, commands and parameters, variable mistakes. "
            "Returns findings with line and column. Use it on every script before proposing it.",
            schema({"script": {"type": "string", "description": "RouterOS commands, one per line"}}, ["script"]),
            validate_routeros,
        ),
        AgentTool(
            "list_skill_names",
            "The names of the RouterOS knowledge skills that can be opened with the skill tool.",
            schema({}),
            list_skill_names,
        ),
        AgentTool(
            "read_skill_file",
            "Read a reference page from a RouterOS knowledge skill, for example skill 'routeros-firewall' and path 'references/INDEX.md'. "
            "Long pages come in parts; pass 'offset' to continue.",
            schema(
                {
                    "skill": {"type": "string", "description": "Skill name, for example routeros-firewall"},
                    "path": {"type": "string", "description": "Path inside the skill folder, for example references/INDEX.md"},
                    "offset": {"type": "integer", "description": "Character offset to continue a long page"},
                },
                ["skill", "path"],
            ),
            read_skill,
        ),
    ]
    return tools
