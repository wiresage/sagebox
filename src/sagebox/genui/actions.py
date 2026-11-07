"""The actions a generated view can trigger, as typed templates.

A button in a view names an action and gives it inputs. The model never writes the commands: each action validates its inputs with
strict patterns and renders the RouterOS command from a fixed template, so a form can only ever propose what this file allows.
The result is a change request like any other: checked, shown on an approval card, and applied only when a person approves it.
"""

from __future__ import annotations

import ipaddress
import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError

from sagebox.routeros.edits import menu_command, render_edit
from sagebox.routeros.quoting import ros_string
from sagebox.routeros.views import TABLES

_SAFE_VALUE = re.compile(r"^[A-Za-z0-9._-]+$")
Interface = Annotated[str, StringConstraints(pattern=r"^[A-Za-z][A-Za-z0-9._@-]{0,30}$")]
RouterRef = Annotated[str, StringConstraints(min_length=1, max_length=64)]
Comment = Annotated[str, StringConstraints(max_length=64, pattern=r"^[^\x00-\x1f\x7f]*$")]


def ros_value(value: str) -> str:
    """A value for a command line: bare when it is plain, a quoted string otherwise. Never raw text."""
    return value if _SAFE_VALUE.fullmatch(value) else ros_string(value)


class Inputs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    router: RouterRef


class AddVlanInputs(Inputs):
    name: Annotated[str, StringConstraints(pattern=r"^[A-Za-z][A-Za-z0-9._-]{0,30}$")]
    vlan_id: Annotated[int, Field(ge=1, le=4094)]
    interface: Interface
    comment: Comment = ""


class SetIdentityInputs(Inputs):
    name: Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9][A-Za-z0-9._ -]{0,62}$")]


class AddAddressInputs(Inputs):
    address: str
    interface: Interface
    comment: Comment = ""


class EditRowInputs(Inputs):
    """One edit of one row of a table view (see ``routeros/edits.py``). Made by the table's own buttons, not by a view's Button."""

    table: Annotated[str, StringConstraints(max_length=40)]
    op: Literal["add", "set", "remove", "enable", "disable"]
    id: str | None = None
    values: dict[Annotated[str, StringConstraints(max_length=30)], str | int | float | bool | None] = Field(
        default_factory=dict, max_length=14
    )
    #: A few words that name the row, for the title of the change. Shown, never put in a command.
    label: Annotated[str, StringConstraints(max_length=80)] = ""


@dataclass(frozen=True)
class Rendered:
    title: str
    summary: str
    script: str


@dataclass(frozen=True)
class ActionSpec:
    name: str
    description: str
    inputs: type[Inputs]
    render: Callable[[Any], Rendered]

    def usage(self) -> str:
        fields = []
        for field, info in self.inputs.model_fields.items():
            fields.append(field if info.is_required() else f"{field}?")
        return f"{self.name}({', '.join(fields)}): {self.description}"


def _add_vlan(inputs: AddVlanInputs) -> Rendered:
    parts = [
        "/interface vlan add",
        f"name={ros_value(inputs.name)}",
        f"vlan-id={inputs.vlan_id}",
        f"interface={ros_value(inputs.interface)}",
    ]
    if inputs.comment:
        parts.append(f"comment={ros_string(inputs.comment)}")
    return Rendered(
        title=f"Add VLAN {inputs.vlan_id} on {inputs.interface}",
        summary=f"Adds the VLAN interface {inputs.name} with VLAN ID {inputs.vlan_id} on {inputs.interface}. It adds one interface and changes nothing else.",
        script=" ".join(parts),
    )


def _set_identity(inputs: SetIdentityInputs) -> Rendered:
    return Rendered(
        title=f"Rename the router to {inputs.name}",
        summary=f"Sets the system identity to {inputs.name}.",
        script=f"/system identity set name={ros_string(inputs.name)}",
    )


def _add_address(inputs: AddAddressInputs) -> Rendered:
    try:
        interface = ipaddress.IPv4Interface(inputs.address)
    except ValueError as exc:
        raise ValueError("address must be an IPv4 address with a prefix length, for example 192.168.88.1/24") from exc
    if "/" not in inputs.address:
        raise ValueError("address must include the prefix length, for example 192.168.88.1/24")
    parts = ["/ip address add", f"address={interface.with_prefixlen}", f"interface={ros_value(inputs.interface)}"]
    if inputs.comment:
        parts.append(f"comment={ros_string(inputs.comment)}")
    return Rendered(
        title=f"Add {interface.with_prefixlen} to {inputs.interface}",
        summary=f"Adds the address {interface.with_prefixlen} to {inputs.interface}.",
        script=" ".join(parts),
    )


def _edit_row(inputs: EditRowInputs) -> Rendered:
    table = TABLES.get(inputs.table)
    if table is None:
        raise ValueError(f"Unknown table '{inputs.table}'.")
    script, names = render_edit(inputs.table, table.menu, inputs.op, inputs.id, dict(inputs.values))
    label = " ".join("".join(c for c in inputs.label if c.isprintable()).split()) or (inputs.id or "a new row")
    path = menu_command(table.menu)
    title = {
        "add": f"Add {label} to {table.title}",
        "set": f"Change {label} in {table.title}",
        "remove": f"Remove {label} from {table.title}",
        "enable": f"Enable {label} in {table.title}",
        "disable": f"Disable {label} in {table.title}",
    }[inputs.op]
    summary = {
        "add": f"Adds one row to {path}.",
        "set": f"Sets {', '.join(names)} on one row of {path}.",
        "remove": f"Removes one row from {path}.",
        "enable": f"Enables one row of {path}.",
        "disable": f"Disables one row of {path}.",
    }[inputs.op] + " It changes nothing else."
    return Rendered(title=title, summary=summary, script=script)


ROW_EDIT = ActionSpec("routeros.edit_row", "add, change, switch or remove a row of a table view", EditRowInputs, _edit_row)

ACTIONS: dict[str, ActionSpec] = {
    spec.name: spec
    for spec in (
        ActionSpec("routeros.add_vlan", "add a VLAN interface on an interface", AddVlanInputs, _add_vlan),
        ActionSpec("routeros.set_identity", "rename the router", SetIdentityInputs, _set_identity),
        ActionSpec("routeros.add_address", "add an IPv4 address to an interface", AddAddressInputs, _add_address),
    )
}


class ActionNotFound(LookupError):
    pass


class InvalidInputs(ValueError):
    """The inputs of an action are not valid. ``problems`` is a list of ``(field, message)``."""

    def __init__(self, problems: list[tuple[str, str]]) -> None:
        super().__init__("; ".join(f"{field}: {message}" for field, message in problems))
        self.problems = problems


def action_for(name: str) -> ActionSpec:
    try:
        return ACTIONS[name]
    except KeyError:
        raise ActionNotFound(f"Unknown action {name!r}. Known actions: {', '.join(ACTIONS)}.") from None


def render_action(name: str, context: dict[str, Any]) -> tuple[Inputs, Rendered]:
    """Validate the inputs of an action and render its command. Raises ``ActionNotFound`` or ``InvalidInputs``."""
    spec = ROW_EDIT if name == ROW_EDIT.name else action_for(name)
    try:
        inputs = spec.inputs.model_validate(context)
        return inputs, spec.render(inputs)
    except ValidationError as exc:
        raise InvalidInputs([(".".join(str(p) for p in e["loc"]) or "inputs", e["msg"]) for e in exc.errors()]) from exc
    except ValueError as exc:
        raise InvalidInputs([("inputs", str(exc))]) from exc


def context_problems(name: str, keys: set[str]) -> list[str]:
    """What is wrong with the context keys a button gives its action, so the view can be fixed before it is shown."""
    spec = action_for(name)
    fields = spec.inputs.model_fields
    problems = [f"'{key}' is not an input of {name}" for key in sorted(keys - fields.keys())]
    problems += [
        f"{name} needs the input '{field}'" for field, info in fields.items() if info.is_required() and field not in keys
    ]
    return problems


def describe() -> str:
    return "\n".join(f"- {spec.usage()}" for spec in ACTIONS.values())
