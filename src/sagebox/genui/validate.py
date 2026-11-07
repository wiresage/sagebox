"""Turning what the model wrote into a view that is safe to draw, or into a list of problems it can fix.

The model gives a title, a flat list of components and optionally a data model. This module checks every component against the
catalog (``catalog.py``), the graph (one root, no missing or shared or cyclic children, nothing unreachable), the actions the
buttons name, and the sizes; then it wraps the result in A2UI v0.9 messages (``createSurface``, ``updateComponents``,
``updateDataModel``) built with the A2UI SDK models. The front end checks them again before drawing. This is the only module that
imports the A2UI SDK.
"""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass
from typing import Any

from a2ui.core.schema.v0_9.server_to_client import (
    CreateSurface,
    CreateSurfaceMessage,
    UpdateComponents,
    UpdateComponentsMessage,
    UpdateDataModel,
    UpdateDataModelMessage,
)
from pydantic import ValidationError

from sagebox.genui.actions import ACTIONS, ActionNotFound, context_problems
from sagebox.genui.catalog import CATALOG_ID, ROOT_ID, Button, DataTable, children_of, component_adapter
from sagebox.routeros.edits import EDITS

MAX_COMPONENTS = 80
MAX_DEPTH = 8
MAX_DATA_CHARS = 20_000


@dataclass(frozen=True)
class View:
    surface_id: str
    title: str
    messages: list[dict[str, Any]]


class InvalidView(ValueError):
    def __init__(self, problems: list[str]) -> None:
        super().__init__("; ".join(problems))
        self.problems = problems


def _where(index: int, raw: Any) -> str:
    if isinstance(raw, dict):
        return f"components[{index}] ({raw.get('component', '?')} '{raw.get('id', '?')}')"
    return f"components[{index}]"


def _json_depth(value: Any, depth: int = 0) -> int:
    if isinstance(value, dict):
        return max([_json_depth(v, depth + 1) for v in value.values()], default=depth + 1)
    if isinstance(value, list):
        return max([_json_depth(v, depth + 1) for v in value], default=depth + 1)
    return depth


def build_view(title: str, components: Any, data: Any = None) -> View:
    """Check a view and return its A2UI messages. Raises ``InvalidView`` with every problem found, not only the first."""
    problems: list[str] = []
    if not isinstance(components, list) or not components:
        raise InvalidView(["'components' must be a list with at least one component."])
    if len(components) > MAX_COMPONENTS:
        raise InvalidView([f"A view holds at most {MAX_COMPONENTS} components; this one has {len(components)}."])
    if data is not None:
        if not isinstance(data, dict):
            problems.append("'data' must be an object.")
        elif len(json.dumps(data, default=str)) > MAX_DATA_CHARS or _json_depth(data) > 6:
            problems.append(f"'data' is too large or too deeply nested (at most {MAX_DATA_CHARS} characters and 6 levels).")

    parsed: dict[str, Any] = {}
    wire: list[dict[str, Any]] = []
    for index, raw in enumerate(components):
        try:
            component = component_adapter.validate_python(raw)
        except ValidationError as exc:
            for error in exc.errors()[:4]:
                where = ".".join(str(part) for part in error["loc"][1:]) or "component"
                problems.append(f"{_where(index, raw)}: {where}: {error['msg']}")
            continue
        if component.id in parsed:
            problems.append(f"{_where(index, raw)}: the id '{component.id}' is used twice.")
            continue
        parsed[component.id] = component
        wire.append(component.model_dump(mode="json", exclude_none=True))

    problems += _graph_problems(parsed)
    problems += _action_problems(parsed)
    problems += _edit_problems(parsed)
    if problems:
        raise InvalidView(problems)

    surface_id = f"view-{uuid.uuid4().hex[:8]}"
    messages: list[Any] = [
        CreateSurfaceMessage(create_surface=CreateSurface(surface_id=surface_id, catalog_id=CATALOG_ID)),
        UpdateComponentsMessage(update_components=UpdateComponents(surface_id=surface_id, components=wire)),
    ]
    if data:
        messages.append(UpdateDataModelMessage(update_data_model=UpdateDataModel(surface_id=surface_id, path="/", value=data)))
    return View(
        surface_id, " ".join(title.split())[:120] or "View", [m.model_dump(by_alias=True, exclude_none=True) for m in messages]
    )


def _graph_problems(parsed: dict[str, Any]) -> list[str]:
    if not parsed:
        return []
    if ROOT_ID not in parsed:
        return [f"No component has the id '{ROOT_ID}'. The view starts at the component with that id."]
    problems: list[str] = []
    parents: dict[str, str] = {}
    for component in parsed.values():
        for child in children_of(component):
            if child not in parsed:
                problems.append(f"'{component.id}' names the child '{child}', which is not in the list.")
            elif child in parents:
                problems.append(
                    f"'{child}' is a child of both '{parents[child]}' and '{component.id}'; a component has one parent."
                )
            else:
                parents[child] = component.id
    if problems:
        return problems

    seen: set[str] = set()

    def walk(component_id: str, depth: int, trail: tuple[str, ...]) -> None:
        if component_id in trail:
            problems.append(f"'{component_id}' contains itself.")
            return
        if depth > MAX_DEPTH:
            problems.append(f"The view is nested more than {MAX_DEPTH} levels deep.")
            return
        seen.add(component_id)
        for child in children_of(parsed[component_id]):
            walk(child, depth + 1, (*trail, component_id))

    walk(ROOT_ID, 1, ())
    unreachable = sorted(set(parsed) - seen)
    if unreachable and not problems:
        problems.append(f"These components are not reachable from '{ROOT_ID}': {', '.join(unreachable)}.")
    return problems


def _action_problems(parsed: dict[str, Any]) -> list[str]:
    problems: list[str] = []
    for component in parsed.values():
        if not isinstance(component, Button):
            continue
        event = component.action.event
        try:
            for problem in context_problems(event.name, set(event.context or {})):
                problems.append(f"Button '{component.id}': {problem}.")
        except ActionNotFound:
            problems.append(f"Button '{component.id}': unknown action '{event.name}'. Known actions: {', '.join(ACTIONS)}.")
    return problems


def _edit_problems(parsed: dict[str, Any]) -> list[str]:
    problems: list[str] = []
    for component in parsed.values():
        if not isinstance(component, DataTable) or not component.editable:
            continue
        if component.source is None:
            problems.append(f"DataTable '{component.id}': editable needs a live source, not fixed rows.")
        elif component.source.table not in EDITS:
            problems.append(
                f"DataTable '{component.id}': the table '{component.source.table}' cannot be edited. Editable: {', '.join(EDITS)}."
            )
    return problems
