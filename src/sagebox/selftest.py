"""``sagebox self-test``: starts the app in demo mode and checks that everything it needs is present and answering.

It runs the same way from a source tree and inside a frozen installer, which is its main job: it proves that the bundled web UI,
the command database and the data files were packaged, without a visible window and without a router.
"""

from __future__ import annotations

import asyncio
import os
import re
import sys
from collections.abc import Callable

import httpx

from sagebox.security import TOKEN_HEADER
from sagebox.server import start_server
from sagebox.state import build_state


def server_checks() -> list[tuple[str, str | None]]:
    """(check name, problem or None) for every server side check."""
    results: list[tuple[str, str | None]] = []
    running = start_server(build_state(demo=True))

    def check(name: str, fn: Callable[[], None]) -> None:
        try:
            fn()
        except Exception as exc:
            results.append((name, f"{type(exc).__name__}: {exc}"))
        else:
            results.append((name, None))

    try:
        with httpx.Client(base_url=running.base_url, headers={TOKEN_HEADER: running.token}, timeout=15) as http:
            routers: list[dict[str, str]] = []

            def health() -> None:
                assert http.get("/api/health").json()["status"] == "ok"

            def api_needs_token() -> None:
                assert httpx.get(f"{running.base_url}/api/routers", timeout=10).status_code == 401

            def demo_routers() -> None:
                routers.extend(http.get("/api/routers").json())
                assert len(routers) >= 2, routers

            def dashboard() -> None:
                rid = routers[0]["id"]
                assert http.post(f"/api/routers/{rid}/connect").json()["connected"] is True
                assert http.get(f"/api/routers/{rid}/dashboard").json()["info"]["version"]

            def table() -> None:
                rid = routers[0]["id"]
                assert http.get(f"/api/routers/{rid}/tables/interfaces").json()["rows"]

            def ui_page() -> None:
                page = http.get("/")
                assert page.status_code == 200 and 'id="root"' in page.text, "the built UI is missing"
                scripts = re.findall(r'src="(/assets/[^"]+\.js)"', page.text)
                assert scripts, "the UI page has no script"
                assert http.get(scripts[0]).status_code == 200

            def command_database() -> None:
                results_ = http.get("/api/search", params={"q": "firewall filter"}).json()["results"]
                assert results_, "the RouterOS command database is missing"

            def script_check() -> None:
                from sagebox.routeros.lsp import check_script

                assert not [f for f in check_script("/ip address print\n") if f.severity == "error"]

            def agent_files() -> None:
                from sagebox.agent.prompt import system_prompt
                from sagebox.agent.skills import list_skills, skills_dir

                assert "SageBox assistant" in system_prompt({"propose_change", "render_ui"}), (
                    "the system prompt files are missing"
                )
                root = skills_dir()
                if getattr(sys, "frozen", False) or root is not None:
                    assert root is not None and "routeros-fundamentals" in list_skills(root), "the bundled skills are missing"

            def generated_views() -> None:
                from sagebox.genui import build_view

                view = build_view("t", [{"id": "root", "component": "Text", "text": "x"}])
                assert len(view.messages) == 2

            def agent_runtime_library() -> None:
                from copilot import CopilotClient, Tool, ToolSet  # noqa: F401  (importing is the check)

                assert ToolSet().add_custom("*").to_list() == ["custom:*"]

            def router_tools_process() -> None:
                from sagebox.agent.mcp_bridge import probe

                names = asyncio.run(asyncio.wait_for(probe(), 90))
                assert {"get_system_resource", "list_interfaces"} <= set(names) and "clear_logs" not in names, names

            check("server answers /api/health", health)
            check("the API needs the token", api_needs_token)
            check("demo routers are saved", demo_routers)
            check("dashboard of a demo router", dashboard)
            check("interfaces table", table)
            check("the built UI is served", ui_page)
            check("RouterOS command database (search)", command_database)
            check("script check (routeros-lsp)", script_check)
            check("assistant prompt and bundled skills", agent_files)
            check("generated view checks (A2UI)", generated_views)
            check("Copilot SDK library", agent_runtime_library)
            check("router tools process (mikrotik-mcp)", router_tools_process)
    finally:
        running.stop()
    return results


def window_check(timeout: float = 60.0, no_sandbox: bool = False) -> str | None:
    """Load the UI in a real (offscreen) Qt WebEngine view. Returns a problem, or None."""
    if no_sandbox:
        os.environ["QTWEBENGINE_DISABLE_SANDBOX"] = "1"
    # No visible window: the check must not flash a window at the user or need a display (CI, containers, servers).
    if not os.environ.get("SAGEBOX_SELFTEST_VISIBLE"):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", "--disable-gpu")  # no GPU without a display
    try:
        from sagebox.desktop.selftest import load_ui
    except ImportError as exc:
        return f"The desktop extra (PySide6) is not installed: {exc}"
    running = start_server(build_state(demo=True))
    try:
        return load_ui(running.url, timeout)
    finally:
        running.stop()


def run(*, window: bool = True, no_sandbox: bool = False) -> int:
    failed = 0
    for name, problem in server_checks():
        print(f"  {'ok  ' if problem is None else 'FAIL'} {name}{'' if problem is None else f': {problem}'}")
        failed += problem is not None
    if window:
        problem = window_check(no_sandbox=no_sandbox)
        print(
            f"  {'ok  ' if problem is None else 'FAIL'} the UI renders in a Qt WebEngine view{'' if problem is None else f': {problem}'}"
        )
        failed += problem is not None
    print("self-test failed" if failed else "self-test ok")
    return 1 if failed else 0
