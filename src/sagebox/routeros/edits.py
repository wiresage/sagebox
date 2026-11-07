"""Editing the rows of a table view: what each table lets a person add, change, switch off or remove, and the commands that does.

Every value is validated and quoted here. A form, or a view the model wrote, can only ever propose what this file renders, and the
result is a change request like any other: checked, shown on an approval card and applied only when a person approves it.
"""

from __future__ import annotations

import ipaddress
import re
from dataclasses import dataclass
from typing import Any

from sagebox.routeros.quoting import ros_string

_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._@-]{0,30}$")
_ID = re.compile(r"^\*[0-9A-Fa-f]{1,8}$")
_MAC = re.compile(r"^([0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}$")
_PORTS = re.compile(r"^\d{1,5}(-\d{1,5})?(,\d{1,5}(-\d{1,5})?)*$")
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")
OPERATIONS = ("add", "set", "remove", "enable", "disable")


@dataclass(frozen=True)
class Field:
    name: str
    label: str
    #: text, name, ipv4, ipv4cidr, ipv4net, gateway, int, enum, ports or mac.
    kind: str = "text"
    options: tuple[str, ...] = ()
    low: int = 0
    high: int = 0
    #: A new row needs a value for it.
    required: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "label": self.label,
            "kind": self.kind,
            "options": list(self.options),
            "required": self.required,
        }


@dataclass(frozen=True)
class EditSpec:
    fields: tuple[Field, ...]
    can_add: bool = True
    can_remove: bool = True
    can_toggle: bool = True

    def to_dict(self) -> dict[str, Any]:
        return {
            "fields": [f.to_dict() for f in self.fields],
            "can_add": self.can_add,
            "can_remove": self.can_remove,
            "can_toggle": self.can_toggle,
        }


_COMMENT = Field("comment", "Comment")
_PROTOCOL = Field("protocol", "Protocol", "enum", ("tcp", "udp", "icmp"))
_ADDRESS_MATCH = (
    Field("src-address", "Source address", "ipv4net"),
    Field("dst-address", "Destination address", "ipv4net"),
    Field("dst-port", "Destination port", "ports"),
    Field("in-interface", "In interface", "name"),
    Field("out-interface", "Out interface", "name"),
)

#: By table view name (see ``views.py``). A table that is not here cannot be edited.
EDITS: dict[str, EditSpec] = {
    "interfaces": EditSpec(
        (Field("name", "Name", "name"), Field("mtu", "MTU", "int", low=68, high=65535), _COMMENT), can_add=False, can_remove=False
    ),
    "ip-addresses": EditSpec(
        (
            Field("address", "Address (with prefix)", "ipv4cidr", required=True),
            Field("interface", "Interface", "name", required=True),
            _COMMENT,
        )
    ),
    "routes": EditSpec(
        (
            Field("dst-address", "Destination", "ipv4cidr", required=True),
            Field("gateway", "Gateway", "gateway", required=True),
            Field("distance", "Distance", "int", low=1, high=255),
            _COMMENT,
        )
    ),
    "firewall-filter": EditSpec(
        (
            Field("chain", "Chain", "enum", ("input", "forward", "output"), required=True),
            Field("action", "Action", "enum", ("accept", "drop", "reject", "passthrough", "log"), required=True),
            _PROTOCOL,
            *_ADDRESS_MATCH,
            _COMMENT,
        )
    ),
    "firewall-nat": EditSpec(
        (
            Field("chain", "Chain", "enum", ("srcnat", "dstnat"), required=True),
            Field("action", "Action", "enum", ("masquerade", "src-nat", "dst-nat", "accept"), required=True),
            _PROTOCOL,
            *_ADDRESS_MATCH,
            Field("to-addresses", "To address", "ipv4"),
            Field("to-ports", "To ports", "ports"),
            _COMMENT,
        )
    ),
    "dhcp-leases": EditSpec(
        (Field("address", "Address", "ipv4", required=True), Field("mac-address", "MAC address", "mac", required=True), _COMMENT)
    ),
}


def _word(raw: Any) -> str:
    if isinstance(raw, bool) or not isinstance(raw, str | int):
        raise ValueError("must be text or a number")
    return str(raw).strip()


def _value(field: Field, raw: Any) -> str:
    """The value as it goes on the command line. Raises ``ValueError`` with a reason the person can act on."""
    text = _word(raw)
    kind = field.kind
    if kind == "text":
        if len(text) > 100 or _CONTROL.search(text):
            raise ValueError("must be at most 100 characters, without control characters")
        return ros_string(text)
    if kind == "name":
        if not _NAME.fullmatch(text):
            raise ValueError("must be a name of letters, digits, dots, dashes, underscores or @, at most 31 characters")
        return text
    if kind == "enum":
        if text not in field.options:
            raise ValueError(f"must be one of: {', '.join(field.options)}")
        return text
    if kind == "int":
        if not re.fullmatch(r"\d{1,6}", text) or not field.low <= int(text) <= field.high:
            raise ValueError(f"must be a whole number from {field.low} to {field.high}")
        return str(int(text))
    if kind == "mac":
        if not _MAC.fullmatch(text):
            raise ValueError("must be a MAC address like 00:0C:29:AB:CD:EF")
        return text.upper()
    if kind == "ports":
        if not _PORTS.fullmatch(text) or any(int(n) > 65535 for n in re.findall(r"\d+", text)):
            raise ValueError("must be ports like 80 or 80,443 or 1000-2000")
        return text
    if kind == "gateway" and _NAME.fullmatch(text) and not re.fullmatch(r"[\d.]+", text):
        return text
    if kind in ("ipv4", "gateway"):
        try:
            return str(ipaddress.IPv4Address(text))
        except ValueError:
            raise ValueError("must be an IPv4 address" + (" or an interface name" if kind == "gateway" else "")) from None
    if kind == "ipv4cidr" and "/" not in text:
        raise ValueError("must include the prefix length, like 192.168.88.1/24")
    try:
        interface = ipaddress.IPv4Interface(text)
    except ValueError:
        raise ValueError("must be an IPv4 address with a prefix length, like 192.168.88.1/24") from None
    return interface.with_prefixlen if "/" in text else str(interface.ip)


def menu_command(menu: str) -> str:
    """``/ip/address`` as the command path ``/ip address``."""
    return "/" + " ".join(part for part in menu.split("/") if part)


def render_edit(table: str, menu: str, op: str, row_id: str | None, values: dict[str, Any]) -> tuple[str, list[str]]:
    """The command for one edit of one table, and the names of the fields it sets. Raises ``ValueError`` when it is not allowed."""
    spec = EDITS.get(table)
    if spec is None:
        raise ValueError(f"The table '{table}' cannot be edited. Editable tables: {', '.join(EDITS)}.")
    if op not in OPERATIONS:
        raise ValueError(f"The operation must be one of: {', '.join(OPERATIONS)}.")
    if (
        (op == "add" and not spec.can_add)
        or (op == "remove" and not spec.can_remove)
        or (op in ("enable", "disable") and not spec.can_toggle)
    ):
        raise ValueError(f"'{op}' is not available for {table}.")
    base = menu_command(menu)
    if op != "add":
        if row_id is None or not _ID.fullmatch(row_id):
            raise ValueError("A row is named by its id, like *3.")
        if op != "set":
            return f"{base} {op} {row_id}", []
    fields = {f.name: f for f in spec.fields}
    unknown = sorted(set(values) - fields.keys())
    if unknown:
        raise ValueError(f"These fields cannot be set on {table}: {', '.join(unknown)}.")
    parts: list[str] = []
    problems: list[str] = []
    for name, field in fields.items():
        raw = values.get(name)
        try:
            empty = raw is None or _word(raw) == ""
            if empty:
                if field.required and op == "add":
                    problems.append(f"{field.label} is needed")
                elif op == "set" and raw is not None and field.kind == "text":
                    parts.append(f'{name}=""')  # an emptied comment is cleared
                continue
            parts.append(f"{name}={_value(field, raw)}")
        except ValueError as exc:
            problems.append(f"{field.label} {exc}")
    if problems:
        raise ValueError("; ".join(problems))
    if not parts:
        raise ValueError("Nothing to change.")
    names = [p.split("=", 1)[0] for p in parts]
    if op == "add":
        return f"{base} add {' '.join(parts)}", names
    return f"{base} set {row_id} {' '.join(parts)}", names
