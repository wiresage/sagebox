"""Quoting and validation for values that end up inside a RouterOS command.

Everything a user or a model can influence passes through here before it is placed in a command. The rule of the project:
never an f-string around untrusted text, always a validator and ``ros_quoted``.
"""

from __future__ import annotations

import re

_MENU_PATH = re.compile(r"^(/[a-z0-9]+(?:-[a-z0-9]+)*)+$")
_PROPERTY = re.compile(r"^[a-z][a-z0-9]*(?:[-.][a-z0-9]+)*$")
_ITEM_ID = re.compile(r"^\*[0-9A-Fa-f]+$")
_NAME = re.compile(r"^[^\x00-\x1f\x7f\"\\$`]{1,64}$")
_CONTROL = re.compile(r"[\x00-\x08\x0a-\x1f\x7f]")


def ros_quoted(value: str) -> str:
    r"""Escape a value for use inside a RouterOS double-quoted string.

    Inside double quotes a backslash is an escape, ``"`` ends the string and ``$`` starts a variable. The backslash goes first,
    or it would escape the escapes added after it. Control characters (a newline would end the command line) are refused.
    """
    if _CONTROL.search(value):
        raise ValueError("control characters are not allowed in a RouterOS value")
    return value.replace("\\", "\\\\").replace('"', '\\"').replace("$", "\\$")


def ros_string(value: str) -> str:
    """The value as a complete double-quoted RouterOS string literal."""
    return f'"{ros_quoted(value)}"'


def valid_menu_path(path: str) -> str:
    """A RouterOS menu path such as ``/ip/firewall/filter``. Lower case words and hyphens only."""
    if not _MENU_PATH.fullmatch(path):
        raise ValueError(f"not a valid menu path: {path!r}")
    return path


def valid_property(name: str) -> str:
    """A property name such as ``dst-address`` or ``.id``-free names. Used for ``where`` filters."""
    if not _PROPERTY.fullmatch(name):
        raise ValueError(f"not a valid property name: {name!r}")
    return name


def valid_item_id(item_id: str) -> str:
    """An internal item id such as ``*1A``."""
    if not _ITEM_ID.fullmatch(item_id):
        raise ValueError(f"not a valid item id: {item_id!r}")
    return item_id.upper()


def valid_name(name: str) -> str:
    """An item or interface name as RouterOS allows it, without characters that need escaping inside quotes."""
    if not _NAME.fullmatch(name):
        raise ValueError(f"not a valid name: {name!r}")
    return name
