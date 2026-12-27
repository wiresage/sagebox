"""Builders for the read commands SageBox sends. They return one line of RouterOS script.

Reads are answered as JSON by the router itself::

    :put [:serialize to=json options=json.no-string-conversion [/ip/address print detail as-value]]

``print detail as-value`` returns every property with native types; plain ``print as-value`` returns a reduced set. The
``json.no-string-conversion`` option stops RouterOS from turning strings that look like numbers into floats.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Final

from sagebox.routeros.quoting import ros_string, valid_item_id, valid_menu_path, valid_name, valid_property

_SERIALIZE: Final = ":serialize to=json options=json.no-string-conversion"

#: A where filter value: text (always quoted), a number, or a boolean.
WhereValue = str | int | bool


def _where_clause(where: Mapping[str, WhereValue] | None) -> str:
    if not where:
        return ""
    parts: list[str] = []
    for key, value in where.items():
        if key == ".id":
            # The one property that is not a plain name; it takes an internal id and no quotes.
            parts.append(f".id={valid_item_id(str(value))}")
            continue
        name = valid_property(key)
        if isinstance(value, bool):
            parts.append(f"{name}={'yes' if value else 'no'}")
        elif isinstance(value, int):
            parts.append(f"{name}={value}")
        else:
            parts.append(f"{name}={ros_string(value)}")
    return " where " + " ".join(parts)


def read_rows(
    menu: str,
    *,
    where: Mapping[str, WhereValue] | None = None,
    limit: int | None = None,
    tail: bool = False,
) -> str:
    """All items of ``menu`` (or the first ``limit``, or the last ``limit`` with ``tail``) as ``{"total": n, "rows": [...]}``."""
    valid_menu_path(menu)
    select = f"[{menu} print detail as-value{_where_clause(where)}]"
    if limit is None:
        return f':local a {select}; :put [{_SERIALIZE} ({{"total"=[:len $a];"rows"=$a}})]'
    if limit < 1:
        raise ValueError("limit must be at least 1")
    start = f"([:len $a]-{limit})" if tail else "0"
    stop = "[:len $a]" if tail else f"{limit}"
    return (
        f":local a {select}; :local n [:len $a]; :local s {start}; :if ($s<0) do={{:set s 0}}; "
        f':local e {stop}; :if ($e>$n) do={{:set e $n}}; :put [{_SERIALIZE} ({{"total"=$n;"rows"=[:pick $a $s $e]}})]'
    )


def read_single(menu: str) -> str:
    """A menu that holds one configuration (``/system/resource``, ``/system/identity``) as one JSON object."""
    valid_menu_path(menu)
    return f":put [{_SERIALIZE} [{menu} print as-value]]"


def read_plain(menu: str) -> str:
    """``print as-value`` without ``detail``, for menus that refuse it (``/system/health``)."""
    valid_menu_path(menu)
    return f":put [{_SERIALIZE} [{menu} print as-value]]"


def monitor_all_traffic() -> str:
    """One sample of the traffic of every interface at once."""
    return f":put [{_SERIALIZE} [/interface monitor-traffic [find] once as-value]]"


def monitor_traffic(interface: str) -> str:
    """One sample of the traffic of an interface (``rx-bits-per-second`` and friends) as a JSON object."""
    return f":put [{_SERIALIZE} [/interface monitor-traffic {ros_string(valid_name(interface))} once as-value]]"
