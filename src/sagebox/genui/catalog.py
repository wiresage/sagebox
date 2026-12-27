"""The components a generated view may use: the catalog SageBox owns.

A view is a flat list of components in the A2UI v0.9 wire format (``{"id": ..., "component": "Text", ...}``). Everything the model
may say about a component is declared here, and nothing else is accepted: no HTML, no style, no script, no URL, no function call.
The same definitions are exported to ``catalog.json`` (``scripts/gen_catalog.py``), which the front end checks its own component
definitions against, so the two sides cannot drift.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, TypeAdapter

CATALOG_ID = "https://github.com/wiresage/sagebox/genui/catalog/v1"
ROOT_ID = "root"

ComponentId = Annotated[str, StringConstraints(pattern=r"^[A-Za-z][A-Za-z0-9_-]{0,39}$")]
#: A JSON Pointer into the surface's data model, for example ``/form/name``.
Pointer = Annotated[str, StringConstraints(pattern=r"^(/([^~/]|~[01])*)+$", max_length=120)]
Label = Annotated[str, StringConstraints(max_length=200)]
Body = Annotated[str, StringConstraints(max_length=4000)]
Name = Annotated[str, StringConstraints(min_length=1, max_length=64)]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Path(_Strict):
    """A value read from the data model instead of written into the component."""

    path: Pointer


DynamicString = Body | Path
DynamicScalar = Body | int | float | bool | Path


class _Component(_Strict):
    id: ComponentId


class Text(_Component):
    component: Literal["Text"]
    text: DynamicString
    variant: Literal["h2", "h3", "body", "caption"] = "body"


class Column(_Component):
    component: Literal["Column"]
    children: Annotated[list[ComponentId], Field(max_length=30)]
    align: Literal["start", "center", "end", "stretch"] = "stretch"


class Row(_Component):
    component: Literal["Row"]
    children: Annotated[list[ComponentId], Field(max_length=12)]
    align: Literal["start", "center", "end", "stretch"] = "center"
    justify: Literal["start", "center", "end", "spaceBetween"] = "start"


class Card(_Component):
    component: Literal["Card"]
    child: ComponentId
    title: DynamicString | None = None


class Modal(_Component):
    """A button that opens a dialog holding the child. The child is anything in the catalog, a table or a form for example."""

    component: Literal["Modal"]
    label: Label
    title: Label | None = None
    child: ComponentId
    #: Open the dialog as soon as the view is shown, for "show me X in a popup".
    open: bool = False


class Divider(_Component):
    component: Literal["Divider"]


class ActionEvent(_Strict):
    #: One of the actions in ``genui/actions.py``. Checked when the view is built.
    name: Annotated[str, StringConstraints(max_length=60)]
    context: dict[Annotated[str, StringConstraints(max_length=40)], DynamicScalar] | None = None


class EventAction(_Strict):
    event: ActionEvent


class Button(_Component):
    component: Literal["Button"]
    child: ComponentId
    action: EventAction
    variant: Literal["primary", "default"] = "default"


class TextField(_Component):
    component: Literal["TextField"]
    label: DynamicString
    value: Path
    variant: Literal["shortText", "number"] = "shortText"
    placeholder: Label | None = None


class Option(_Strict):
    label: Label
    value: Annotated[str, StringConstraints(max_length=80)]


class SelectField(_Component):
    component: Literal["SelectField"]
    label: DynamicString
    value: Path
    options: Annotated[list[Option], Field(min_length=1, max_length=100)]


class StatCard(_Component):
    component: Literal["StatCard"]
    label: DynamicString
    value: DynamicString
    hint: DynamicString | None = None


class TrafficSource(_Strict):
    feed: Literal["interface-traffic"]
    router: Name
    interface: Name


class LineChart(_Component):
    component: Literal["LineChart"]
    title: Label | None = None
    source: TrafficSource
    height: Annotated[int, Field(ge=120, le=400)] = 200


class TableSource(_Strict):
    feed: Literal["table"]
    router: Name
    #: One of the table views of the app: interfaces, ip-addresses, routes, firewall-filter, firewall-nat, dhcp-leases, logs.
    table: Name


class DataTable(_Component):
    component: Literal["DataTable"]
    title: Label | None = None
    source: TableSource | None = None
    #: With a live source: rows get Edit, Enable or Disable and Remove buttons, and an Add button when the table allows it. Every
    #: change is proposed and waits for approval. Only tables with an edit spec (``routeros/edits.py``) can be editable.
    editable: bool = False
    columns: Annotated[list[Label], Field(max_length=12)] | None = None
    rows: Annotated[list[Annotated[list[str | int | float | bool], Field(max_length=12)]], Field(max_length=200)] | None = None


class Detail(_Strict):
    label: Label
    value: DynamicScalar


class Details(_Component):
    """The properties of one object as label and value pairs, for example everything about one interface."""

    component: Literal["Details"]
    title: Label | None = None
    items: Annotated[list[Detail], Field(min_length=1, max_length=60)]


class CodeBlock(_Component):
    component: Literal["CodeBlock"]
    code: Annotated[str, StringConstraints(max_length=8000)]
    language: Literal["routeros", "text"] = "routeros"


COMPONENTS: dict[str, type[_Component]] = {
    model.model_fields["component"].annotation.__args__[0]: model  # type: ignore[union-attr]
    for model in (
        Text,
        Column,
        Row,
        Card,
        Modal,
        Divider,
        Button,
        TextField,
        SelectField,
        StatCard,
        LineChart,
        DataTable,
        Details,
        CodeBlock,
    )
}

ComponentModel = Annotated[
    Text
    | Column
    | Row
    | Card
    | Modal
    | Divider
    | Button
    | TextField
    | SelectField
    | StatCard
    | LineChart
    | DataTable
    | Details
    | CodeBlock,
    Field(discriminator="component"),
]
component_adapter: TypeAdapter[Any] = TypeAdapter(ComponentModel)


def children_of(component: _Component) -> list[str]:
    """The ids a component holds as children, in order."""
    if isinstance(component, Column | Row):
        return list(component.children)
    if isinstance(component, Card | Button | Modal):
        return [component.child]
    return []


def catalog_schema() -> dict[str, Any]:
    """The catalog as JSON Schema: one entry per component, written to ``catalog.json``."""
    components = {name: model.model_json_schema(mode="validation") for name, model in COMPONENTS.items()}
    return {"catalogId": CATALOG_ID, "protocolVersion": "v0.9", "components": components}


#: What the model is told about the catalog, in the description of ``render_ui``. Kept next to the models so they change together.
DESCRIPTION = """\
Components (flat list; every component has a unique "id"; one must have id "root"; children are named by id).
Text values are a literal string or a binding {"path": "/some/pointer"} into "data".
- Text: text, variant (h2, h3, body, caption). Markdown is shown as plain formatting, never as HTML.
- Column: children [ids], align. Row: children [ids], align, justify.
- Card: child id, optional title. Divider.
- Modal: label (the button that opens it), optional title, child id (anything: a table, a form), open (true shows it at once). Use it when the person asks for a modal, popup or dialog, or for content that is long.
- Button: child id (a Text), action {"event": {"name": <action>, "context": {<input>: literal or {"path": ...}}}}, variant (primary, default).
  The action name must be one of the actions listed below; pressing it proposes a change that the person must still approve.
- TextField: label, value {"path": "/form/x"}, variant (shortText, number), placeholder. SelectField: label, value {"path": ...}, options [{label, value}].
- StatCard: label, value, optional hint.
- LineChart: optional title, source {"feed": "interface-traffic", "router": <title>, "interface": <name>}, height. Live rx and tx of one interface.
- DataTable: optional title, editable (true on a live source gives the person Edit, Enable/Disable, Remove and Add; every change still waits for approval; tables: interfaces, ip-addresses, routes, firewall-filter, firewall-nat, dhcp-leases), and either source {"feed": "table", "router": <title>, "table": <view>} (live; views: interfaces, ip-addresses, routes, firewall-filter, firewall-nat, dhcp-leases, logs) or columns [labels] with rows [[values]].
- Details: optional title, items [{label, value}] (up to 60). The properties of one object, as you read them.
- CodeBlock: code, language (routeros, text). Read only.
Nothing else is accepted: no HTML, style, script, URL, image or function call."""
