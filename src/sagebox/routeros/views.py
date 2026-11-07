"""The hand-built table views. Each is a spec; the UI renders any spec, so adding a view is adding an entry here."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from sagebox.routeros.edits import EDITS
from sagebox.routeros.quoting import valid_menu_path


@dataclass(frozen=True)
class Column:
    key: str
    title: str
    #: How the UI formats it: text, mono, number, bytes, flag, status, list or time.
    kind: str = "text"

    def to_dict(self) -> dict[str, str]:
        return {"key": self.key, "title": self.title, "kind": self.kind}


@dataclass(frozen=True)
class TableSpec:
    name: str
    title: str
    group: str
    menu: str
    columns: tuple[Column, ...]
    description: str = ""
    limit: int = 2000
    tail: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "title": self.title,
            "group": self.group,
            "menu": self.menu,
            "description": self.description,
            "columns": [c.to_dict() for c in self.columns],
            "limit": self.limit,
            "tail": self.tail,
            #: What a person may add, change or remove in this table, or None when it is read only.
            "edit": EDITS[self.name].to_dict() if self.name in EDITS else None,
        }


_SPECS = (
    TableSpec(
        name="interfaces",
        title="Interfaces",
        group="Interfaces",
        menu="/interface",
        columns=(
            Column("name", "Name"),
            Column("type", "Type"),
            Column("running", "Link", "status"),
            Column("disabled", "Disabled", "flag"),
            Column("mtu", "MTU", "number"),
            Column("mac-address", "MAC address", "mono"),
            Column("rx-byte", "Rx", "bytes"),
            Column("tx-byte", "Tx", "bytes"),
            Column("comment", "Comment"),
        ),
        description="Every interface, with link state and traffic counters.",
    ),
    TableSpec(
        name="ip-addresses",
        title="IP addresses",
        group="IP",
        menu="/ip/address",
        columns=(
            Column("address", "Address", "mono"),
            Column("network", "Network", "mono"),
            Column("interface", "Interface"),
            Column("disabled", "Disabled", "flag"),
            Column("dynamic", "Dynamic", "flag"),
            Column("comment", "Comment"),
        ),
        description="Addresses assigned to interfaces.",
    ),
    TableSpec(
        name="routes",
        title="Routes",
        group="IP",
        menu="/ip/route",
        columns=(
            Column("dst-address", "Destination", "mono"),
            Column("gateway", "Gateway", "mono"),
            Column("distance", "Distance", "number"),
            Column("routing-table", "Table"),
            Column("active", "Active", "status"),
            Column("dynamic", "Dynamic", "flag"),
            Column("comment", "Comment"),
        ),
        description="The routing table.",
    ),
    TableSpec(
        name="firewall-filter",
        title="Firewall filter",
        group="Firewall",
        menu="/ip/firewall/filter",
        columns=(
            Column("chain", "Chain"),
            Column("action", "Action"),
            Column("protocol", "Protocol"),
            Column("src-address", "Source", "mono"),
            Column("dst-address", "Destination", "mono"),
            Column("dst-port", "Dst port", "mono"),
            Column("in-interface", "In"),
            Column("out-interface", "Out"),
            Column("disabled", "Disabled", "flag"),
            Column("bytes", "Bytes", "bytes"),
            Column("comment", "Comment"),
        ),
        description="Filter rules in the order RouterOS evaluates them.",
    ),
    TableSpec(
        name="firewall-nat",
        title="Firewall NAT",
        group="Firewall",
        menu="/ip/firewall/nat",
        columns=(
            Column("chain", "Chain"),
            Column("action", "Action"),
            Column("protocol", "Protocol"),
            Column("src-address", "Source", "mono"),
            Column("dst-address", "Destination", "mono"),
            Column("dst-port", "Dst port", "mono"),
            Column("to-addresses", "To address", "mono"),
            Column("to-ports", "To port", "mono"),
            Column("out-interface", "Out"),
            Column("disabled", "Disabled", "flag"),
            Column("comment", "Comment"),
        ),
        description="NAT rules.",
    ),
    TableSpec(
        name="dhcp-leases",
        title="DHCP leases",
        group="IP",
        menu="/ip/dhcp-server/lease",
        columns=(
            Column("address", "Address", "mono"),
            Column("mac-address", "MAC address", "mono"),
            Column("host-name", "Host name"),
            Column("server", "Server"),
            Column("status", "Status"),
            Column("expires-after", "Expires after"),
            Column("dynamic", "Dynamic", "flag"),
            Column("comment", "Comment"),
        ),
        description="DHCP server leases.",
    ),
    TableSpec(
        name="logs",
        title="Logs",
        group="System",
        menu="/log",
        columns=(
            Column("time", "Time", "mono"),
            Column("topics", "Topics", "list"),
            Column("message", "Message"),
        ),
        description="The newest log entries.",
        limit=300,
        tail=True,
    ),
)

TABLES: dict[str, TableSpec] = {spec.name: spec for spec in _SPECS}


class UnknownView(LookupError):
    """No table view has that name."""


def table(name: str) -> TableSpec:
    try:
        return TABLES[name]
    except KeyError:
        raise UnknownView(f"Unknown view {name!r}. Known views: {', '.join(TABLES)}.") from None


def menu_for_browser(path: str) -> str:
    """Validate a menu path asked for by the generic menu browser (read only; the path becomes part of a print command)."""
    return valid_menu_path(path)
