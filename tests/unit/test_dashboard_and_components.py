"""The dashboard metrics, the bundled component versions and the Claude model list."""

from __future__ import annotations

from importlib.metadata import version
from typing import Any

from sagebox.agent.claude_code import parse_models
from sagebox.components import components
from sagebox.routeros.errors import CommandFailed
from sagebox.routeros.fake import FakeRouter
from sagebox.routeros.metrics import read_metrics


def test_metrics_of_a_router() -> None:
    found = read_metrics(FakeRouter())
    assert [c["name"] for c in found["cpus"]] == ["cpu0", "cpu1"]
    assert (found["connections"], found["max_connections"], found["written_sectors"]) == (128, 65_536, 12_408)
    assert found["health"][0] == {"name": "cpu-temperature", "value": "46", "unit": "C"}
    assert {i["name"] for i in found["interfaces"]} >= {"ether1", "ether2"}


def test_a_refused_part_does_not_take_the_others_with_it() -> None:
    class NoSensors(FakeRouter):
        def read_plain(self, menu: str) -> list[dict[str, Any]]:
            raise CommandFailed("bad command name health")

    found = read_metrics(NoSensors())
    assert found["health"] == [] and found["cpus"]


def test_components_report_what_is_installed() -> None:
    found = {c["name"]: c for c in components()}
    assert found["mikrotik-mcp"]["version"] == version("mcp-server-mikrotik")
    assert found["routeros-lsp"]["version"] == version("routeros-lsp")
    assert "routeros-skills" in found


def test_the_cli_default_entry_marks_the_recommended_model_and_is_not_listed() -> None:
    listed = [
        {"value": "default", "resolvedModel": "claude-sonnet-x"},
        {"value": "sonnet", "resolvedModel": "claude-sonnet-x", "displayName": "Sonnet X", "supportedEffortLevels": ["low"]},
        {"value": "claude-old", "resolvedModel": "claude-old", "overflow": True},
    ]
    assert parse_models(listed) == [
        {"id": "sonnet", "name": "Sonnet X", "description": "", "efforts": ["low"], "recommended": True, "more": False},
        {"id": "claude-old", "name": "claude-old", "description": "", "efforts": [], "recommended": False, "more": True},
    ]
