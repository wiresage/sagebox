from __future__ import annotations

import pytest

from sagebox.routeros import commands
from sagebox.routeros.models import RouterInfo, info_from, parse_version
from sagebox.routeros.quoting import ros_quoted, ros_string, valid_item_id, valid_menu_path, valid_name, valid_property

SERIALIZE = ":serialize to=json options=json.no-string-conversion"


def test_read_rows_without_a_limit() -> None:
    assert commands.read_rows("/ip/address") == (
        f':local a [/ip/address print detail as-value]; :put [{SERIALIZE} ({{"total"=[:len $a];"rows"=$a}})]'
    )


def test_read_rows_with_a_limit_takes_the_first_items() -> None:
    script = commands.read_rows("/ip/route", limit=50)
    assert "[/ip/route print detail as-value]" in script
    assert ":local s 0;" in script
    assert ":local e 50;" in script
    assert '"total"=$n;"rows"=[:pick $a $s $e]' in script


def test_read_rows_tail_takes_the_last_items() -> None:
    script = commands.read_rows("/log", limit=300, tail=True)
    assert ":local s ([:len $a]-300);" in script
    assert ":if ($s<0) do={:set s 0}" in script


def test_where_values_are_quoted_and_escaped() -> None:
    script = commands.read_rows("/interface", where={"name": 'a"b$c\\d', "disabled": False, "mtu": 1500})
    assert 'where name="a\\"b\\$c\\\\d" disabled=no mtu=1500]' in script


def test_where_by_id_is_not_quoted() -> None:
    assert "where .id=*1F]" in commands.read_rows("/interface", where={".id": "*1f"})


@pytest.mark.parametrize(
    "menu", ["interface", "/Interface", "/ip address", "/ip/address; /system reboot", "/ip/address\n", "", "/"]
)
def test_bad_menus_are_rejected(menu: str) -> None:
    with pytest.raises(ValueError):
        commands.read_rows(menu)


def test_bad_property_names_are_rejected() -> None:
    with pytest.raises(ValueError):
        commands.read_rows("/interface", where={"name=x; /system reboot; :put y": "a"})
    with pytest.raises(ValueError):
        commands.read_rows("/interface", where={".id": "not-an-id"})


def test_limit_must_be_positive() -> None:
    with pytest.raises(ValueError):
        commands.read_rows("/interface", limit=0)


def test_read_single_and_monitor_traffic() -> None:
    assert commands.read_single("/system/resource") == f":put [{SERIALIZE} [/system/resource print as-value]]"
    assert commands.monitor_traffic("ether1") == f':put [{SERIALIZE} [/interface monitor-traffic "ether1" once as-value]]'
    with pytest.raises(ValueError):
        commands.monitor_traffic('ether1" once; /system reboot; "')


def test_ros_quoted_escapes_in_the_right_order() -> None:
    assert ros_quoted(".*\\.example\\.com$") == ".*\\\\.example\\\\.com\\$"
    assert ros_string('say "hi"') == '"say \\"hi\\""'


def test_control_characters_are_refused() -> None:
    for bad in ("a\nb", "a\rb", "a\x00b", "a\x1bb"):
        with pytest.raises(ValueError):
            ros_quoted(bad)


def test_validators() -> None:
    assert valid_menu_path("/ip/firewall/filter") == "/ip/firewall/filter"
    assert valid_property("dst-address") == "dst-address"
    assert valid_item_id("*1a") == "*1A"
    assert valid_name("bridge-lan") == "bridge-lan"
    assert valid_name("vlan 10 (guest)") == "vlan 10 (guest)"
    for bad in ('a"b', "a$b", "a\\b", "", "x" * 65):
        with pytest.raises(ValueError):
            valid_name(bad)


def test_parse_version() -> None:
    assert parse_version("7.25 (stable)") == (7, 25, 0)
    assert parse_version("7.23.8 (long-term)") == (7, 23, 8)
    assert parse_version("7.26beta4 (development)") == (7, 26, 0)
    assert parse_version("garbage") == (0, 0, 0)


def test_router_info_from_resource_and_identity() -> None:
    info = info_from(
        {
            "version": "7.25 (stable)",
            "board-name": "CHR",
            "architecture-name": "x86_64",
            "uptime": "1d2h",
            "cpu-load": 3,
            "cpu-count": "4",
            "total-memory": 1000,
            "free-memory": 250,
            "total-hdd-space": 100,
            "free-hdd-space": 40,
        },
        {"name": "lab"},
    )
    assert isinstance(info, RouterInfo)
    assert info.identity == "lab"
    assert info.cpu_count == 4  # numbers can arrive as strings
    assert info.memory_used_percent == 75
    assert info.version_tuple == (7, 25, 0)
    assert info.to_dict()["memory_used_percent"] == 75
