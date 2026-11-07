"""Editing rows of the table views: what is allowed, and that nothing a person or a model types can change the command."""

from __future__ import annotations

from typing import Any

import pytest

from sagebox.routeros.edits import EDITS, render_edit
from sagebox.routeros.views import TABLES


def test_every_editable_table_is_a_table_view_and_every_field_has_a_label() -> None:
    assert set(EDITS) <= set(TABLES)
    for spec in EDITS.values():
        assert spec.fields and all(f.label and f.kind for f in spec.fields)
        assert all(f.options for f in spec.fields if f.kind == "enum")
    assert "logs" not in EDITS  # a log is read only
    assert TABLES["ip-addresses"].to_dict()["edit"]["can_add"] is True
    assert TABLES["logs"].to_dict()["edit"] is None


def test_adding_a_row_renders_the_fields_in_order_and_skips_the_empty_ones() -> None:
    script, names = render_edit(
        "ip-addresses", "/ip/address", "add", None, {"comment": "lan", "interface": "ether1", "address": "192.168.88.1/24"}
    )
    assert script == '/ip address add address=192.168.88.1/24 interface=ether1 comment="lan"'
    assert names == ["address", "interface", "comment"]
    script, _ = render_edit(
        "ip-addresses", "/ip/address", "add", None, {"address": "10.0.0.1/8", "interface": "ether2", "comment": ""}
    )
    assert script == "/ip address add address=10.0.0.1/8 interface=ether2"


def test_changing_switching_and_removing_name_the_row_by_its_id() -> None:
    assert (
        render_edit("ip-addresses", "/ip/address", "set", "*3", {"comment": "uplink"})[0] == '/ip address set *3 comment="uplink"'
    )
    assert (
        render_edit("ip-addresses", "/ip/address", "set", "*3", {"comment": ""})[0] == '/ip address set *3 comment=""'
    )  # cleared
    assert render_edit("interfaces", "/interface", "set", "*A", {"mtu": 1400})[0] == "/interface set *A mtu=1400"
    assert render_edit("firewall-filter", "/ip/firewall/filter", "disable", "*12", {})[0] == "/ip firewall filter disable *12"
    assert render_edit("firewall-nat", "/ip/firewall/nat", "enable", "*1", {})[0] == "/ip firewall nat enable *1"
    assert render_edit("dhcp-leases", "/ip/dhcp-server/lease", "remove", "*5", {})[0] == "/ip dhcp-server lease remove *5"


def test_a_firewall_rule_and_a_route_render_their_values() -> None:
    rule = {"chain": "input", "action": "drop", "protocol": "tcp", "src-address": "203.0.113.0/24", "dst-port": "22,8291"}
    script, _ = render_edit("firewall-filter", "/ip/firewall/filter", "add", None, rule)
    assert script == "/ip firewall filter add chain=input action=drop protocol=tcp src-address=203.0.113.0/24 dst-port=22,8291"
    route = {"dst-address": "10.9.0.0/16", "gateway": "192.168.88.2", "distance": "5"}
    assert (
        render_edit("routes", "/ip/route", "add", None, route)[0]
        == "/ip route add dst-address=10.9.0.0/16 gateway=192.168.88.2 distance=5"
    )
    assert render_edit("routes", "/ip/route", "add", None, {"dst-address": "0.0.0.0/0", "gateway": "ether1"})[0].endswith(
        "gateway=ether1"
    )
    lease = {"address": "192.168.88.50", "mac-address": "aa:bb:cc:00:11:22"}
    assert render_edit("dhcp-leases", "/ip/dhcp-server/lease", "add", None, lease)[0].endswith("mac-address=AA:BB:CC:00:11:22")


def test_text_is_quoted_never_pasted() -> None:
    script, _ = render_edit("ip-addresses", "/ip/address", "set", "*1", {"comment": 'x"; /system reboot; "'})
    assert script.startswith('/ip address set *1 comment="')
    assert '\\"' in script and "; /system reboot" in script  # inside the quotes, the quote marks escaped
    assert script.count('"') - script.count('\\"') == 2  # one string, opened and closed once


@pytest.mark.parametrize(
    ("table", "op", "row_id", "values", "expected"),
    [
        ("ip-addresses", "set", "3", {"comment": "x"}, "named by its id"),
        ("ip-addresses", "set", "*3; /system reboot", {"comment": "x"}, "named by its id"),
        ("ip-addresses", "remove", None, {}, "named by its id"),
        ("ip-addresses", "add", None, {"address": "192.168.88.1", "interface": "ether1"}, "prefix length"),
        ("ip-addresses", "add", None, {"address": "999.1.1.1/24", "interface": "ether1"}, "IPv4"),
        ("ip-addresses", "add", None, {"address": "10.0.0.1/24"}, "Interface is needed"),
        ("ip-addresses", "add", None, {"address": "10.0.0.1/24", "interface": "ether1 ; x"}, "Interface must be a name"),
        ("ip-addresses", "set", "*1", {"nonsense": "x"}, "cannot be set"),
        ("ip-addresses", "set", "*1", {}, "Nothing to change"),
        ("ip-addresses", "set", "*1", {"comment": {"a": 1}}, "must be text or a number"),
        ("ip-addresses", "set", "*1", {"comment": "x" * 101}, "at most 100"),
        ("interfaces", "add", None, {"name": "x"}, "not available"),
        ("interfaces", "remove", "*1", {}, "not available"),
        ("interfaces", "set", "*1", {"mtu": "99999"}, "from 68 to 65535"),
        ("firewall-filter", "add", None, {"chain": "input", "action": "explode"}, "one of"),
        ("firewall-filter", "add", None, {"chain": "input", "action": "drop", "dst-port": "80; 81"}, "ports"),
        ("firewall-filter", "add", None, {"chain": "input", "action": "drop", "dst-port": "70000"}, "ports"),
        ("dhcp-leases", "add", None, {"address": "10.0.0.5", "mac-address": "not-a-mac"}, "MAC address"),
        ("logs", "set", "*1", {"message": "x"}, "cannot be edited"),
        ("ip-addresses", "reboot", "*1", {}, "operation must be one of"),
    ],
)
def test_what_is_not_allowed_is_refused_with_a_reason(
    table: str, op: str, row_id: str | None, values: dict[str, Any], expected: str
) -> None:
    with pytest.raises(ValueError, match=expected):
        render_edit(table, "/" + table, op, row_id, values)
