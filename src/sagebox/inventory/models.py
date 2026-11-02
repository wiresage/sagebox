"""Router records.

The shape follows mikrotik-mcp's ``DeviceConfig`` (title, host, port, username, tags, region). The password is not part of the
record: it goes to the OS keychain, and the API only reports whether one is saved.
"""

from __future__ import annotations

import ipaddress
import re
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

_HOSTNAME = re.compile(
    r"^(?=.{1,253}$)([A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?)(\.[A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?)*\.?$"
)

Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)]


def _check_host(value: str) -> str:
    host = value.strip()
    if host.startswith("[") and host.endswith("]"):
        host = host[1:-1]
    try:
        ipaddress.ip_address(host)
    except ValueError:
        if not _HOSTNAME.fullmatch(host):
            raise ValueError("host must be an IP address or a host name") from None
    return host


def _check_tags(values: list[str]) -> list[str]:
    cleaned: list[str] = []
    for value in values:
        tag = value.strip()
        if not tag:
            continue
        if len(tag) > 32:
            raise ValueError("a tag can have at most 32 characters")
        if tag.casefold() not in {t.casefold() for t in cleaned}:
            cleaned.append(tag)
    if len(cleaned) > 20:
        raise ValueError("at most 20 tags")
    return cleaned


class _Fields(BaseModel):
    # Input can carry a password, so validation errors must not echo it back.
    model_config = ConfigDict(hide_input_in_errors=True)


class RouterCreate(_Fields):
    title: Title
    host: str
    port: int = Field(default=22, ge=1, le=65535)
    username: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)] = "admin"
    password: str = Field(default="", repr=False)
    tags: list[str] = Field(default_factory=list)
    region: str | None = Field(default=None, max_length=64)
    notes: str = Field(default="", max_length=2000)

    _host = field_validator("host")(_check_host)
    _tags = field_validator("tags")(_check_tags)


class RouterUpdate(_Fields):
    """A partial update. ``password`` of ``None`` keeps the saved one; an empty string removes it."""

    title: Title | None = None
    host: str | None = None
    port: int | None = Field(default=None, ge=1, le=65535)
    username: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)] | None = None
    password: str | None = Field(default=None, repr=False)
    tags: list[str] | None = None
    region: str | None = Field(default=None, max_length=64)
    notes: str | None = Field(default=None, max_length=2000)

    @field_validator("host")
    @classmethod
    def _host(cls, value: str | None) -> str | None:
        return None if value is None else _check_host(value)

    @field_validator("tags")
    @classmethod
    def _tags(cls, value: list[str] | None) -> list[str] | None:
        return None if value is None else _check_tags(value)


class Router(_Fields):
    id: str
    title: str
    host: str
    port: int
    username: str
    tags: list[str]
    region: str | None
    notes: str
    host_key_fingerprint: str | None
    has_password: bool
    created_at: str
    updated_at: str
