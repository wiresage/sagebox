"""Redaction of credentials in router data before it is sent to a model.

The patterns start from mikrotik-mcp's ``sensitive.py`` and add the RouterOS keys that show up in prints and exports. A
:class:`Redactor` also scrubs the literal secrets SageBox itself holds (router passwords, API keys, the GitHub token), so a
value is removed even when it appears in a shape no pattern knows.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from typing import Any

REDACTED = "***"

_SENSITIVE_KEY = (
    r"(?:password|passphrase|private[-_. ]?key|pre[-_. ]?shared[-_. ]?key|preshared[-_. ]?key|"
    r"wpa2?[-_. ]?pre[-_. ]?shared[-_. ]?key|psk|shared[-_. ]?secret|secret|"
    r"auth(?:entication)?[-_. ]?key|enc(?:ryption)?[-_. ]?key|api[-_. ]?key|access[-_. ]?key|token|community)"
)
_PREFIX = rf"(?P<prefix>(?<!\w)['\"]?{_SENSITIVE_KEY}['\"]?\s*(?:=|:)\s*)"
_QUOTED_VALUE = re.compile(rf"(?i){_PREFIX}(?P<escape>\\?)(?P<quote>['\"])(?:\\.|(?!(?P=quote))[^\\\n])*?(?P=escape)(?P=quote)")
_BARE_VALUE = re.compile(rf"(?i){_PREFIX}(?P<value>(?!\\['\"])[^'\"\s,;\]}}]+)")
_PRIVATE_KEY_BLOCK = re.compile(
    r"-----BEGIN(?: [A-Z0-9]+)? PRIVATE KEY-----.*?-----END(?: [A-Z0-9]+)? PRIVATE KEY-----",
    re.DOTALL,
)


def _is_sensitive_key(key: str) -> bool:
    return bool(re.fullmatch(rf"(?i)['\"]?{_SENSITIVE_KEY}['\"]?", key.strip()))


def redact_text(text: str, secrets: Iterable[str] = ()) -> str:
    """Redact recognizable credentials and the literal ``secrets`` in ``text``, leaving the rest readable."""
    result = _PRIVATE_KEY_BLOCK.sub(REDACTED, text)
    result = _QUOTED_VALUE.sub(
        lambda m: f"{m.group('prefix')}{m.group('escape')}{m.group('quote')}{REDACTED}{m.group('escape')}{m.group('quote')}",
        result,
    )
    result = _BARE_VALUE.sub(lambda m: f"{m.group('prefix')}{REDACTED}", result)
    for secret in sorted({s for s in secrets if s}, key=len, reverse=True):
        if len(secret) >= 4:
            result = result.replace(secret, REDACTED)
        else:
            result = re.sub(rf"(?<!\w){re.escape(secret)}(?!\w)", REDACTED, result)
    return result


def redact_data(value: Any, secrets: Iterable[str] = ()) -> Any:
    """Redact strings inside nested lists, tuples and dicts. A dict value under a sensitive key is replaced entirely."""
    secrets = tuple(secrets)
    if isinstance(value, str):
        return redact_text(value, secrets)
    if isinstance(value, list):
        return [redact_data(item, secrets) for item in value]
    if isinstance(value, tuple):
        return tuple(redact_data(item, secrets) for item in value)
    if isinstance(value, dict):
        return {
            key: REDACTED
            if isinstance(key, str) and _is_sensitive_key(key) and item not in (None, "")
            else redact_data(item, secrets)
            for key, item in value.items()
        }
    return value


class Redactor:
    """Redaction with a set of literal secrets that can grow while the app runs."""

    def __init__(self, secrets: Iterable[str] = ()) -> None:
        self._secrets: set[str] = {s for s in secrets if s}

    def add(self, *secrets: str) -> None:
        self._secrets.update(s for s in secrets if s)

    @property
    def secrets(self) -> frozenset[str]:
        return frozenset(self._secrets)

    def text(self, text: str) -> str:
        return redact_text(text, self._secrets)

    def data(self, value: Any) -> Any:
        return redact_data(value, self._secrets)
