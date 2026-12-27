"""In-memory search.

Three sources, searched together:

- the views of the app ("Interfaces", "Firewall filter", ...);
- every menu, command and parameter of RouterOS, from the command database that ships with routeros-lsp (about 25,000
  entries, built once and kept in memory; building it takes well under a second);
- the live rows of a router, from the tables the user has opened or the first search fetched.

A query is split into words and every word must match, as a prefix of a word or anywhere in the text. A title that starts with
the query ranks first, shorter paths next. Results carry a ``target`` the UI turns into a route.
"""

from __future__ import annotations

import re
import threading
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from routeros_lsp.analyze import bundled_schema

from sagebox.routeros.views import TABLES, TableSpec

_WORD = re.compile(r"[a-z0-9]+")


@dataclass(frozen=True)
class Hit:
    kind: str  # view, menu, command, parameter, row
    title: str
    subtitle: str
    target: dict[str, str]
    score: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return {"kind": self.kind, "title": self.title, "subtitle": self.subtitle, "target": self.target}


def tokens(text: str) -> list[str]:
    return _WORD.findall(text.lower())


def _score(words: list[str], title: str, haystack: str, depth: int = 0) -> float | None:
    """None when a word does not match; else a score where higher is better."""
    if not words:
        return None
    lowered = title.lower()
    total = 0.0
    for word in words:
        if lowered == word:
            total += 100
        elif lowered.startswith(word):
            total += 60
        elif word in lowered:
            total += 35
        elif word in haystack:
            total += 15
        else:
            return None
    return total - depth * 1.5 - len(title) * 0.05


class SchemaIndex:
    """Menus, commands and parameters of RouterOS."""

    def __init__(self) -> None:
        self._entries: list[tuple[Hit, str, int]] = []  # hit, lower-case haystack, depth
        schema = bundled_schema()
        if schema is not None:
            self.version = schema.version
            self._walk(schema.root, "")
        else:
            self.version = ""

    def _walk(self, node: dict[str, Any], path: str) -> None:
        for name, child in (node.get("c") or {}).items():
            child_path = f"{path}/{name}"
            depth = child_path.count("/")
            description = str(child.get("d") or "")
            if child.get("k"):
                menu = path or "/"
                hit = Hit("command", f"{path} {name}".strip(), description, {"type": "menu", "path": menu})
                self._entries.append((hit, f"{child_path} {description}".lower(), depth))
                for arg, info in (child.get("a") or {}).items():
                    sub = f"{info.get('t', '')} {info.get('d', '')}".strip()
                    param = Hit("parameter", f"{path} {name} {arg}".strip(), sub[:140], {"type": "menu", "path": menu})
                    self._entries.append((param, f"{child_path} {arg} {sub}".lower(), depth + 1))
            else:
                hit = Hit("menu", child_path, description, {"type": "menu", "path": child_path})
                self._entries.append((hit, f"{child_path} {description}".lower(), depth))
                self._walk(child, child_path)

    def __len__(self) -> int:
        return len(self._entries)

    def search(self, query: str, limit: int = 12) -> list[Hit]:
        words = tokens(query)
        if not words:
            return []
        scored: list[tuple[float, Hit]] = []
        for hit, haystack, depth in self._entries:
            score = _score(words, hit.title.replace("/", " ").strip(), haystack, depth)
            if score is not None:
                scored.append((score, hit))
        scored.sort(key=lambda pair: -pair[0])
        return [hit for _, hit in scored[:limit]]


def search_views(query: str, router_id: str | None, limit: int = 8) -> list[Hit]:
    """The app's own views, as targets for the router the user is looking at."""
    words = tokens(query)
    if not words:
        return []
    candidates: list[tuple[str, str, dict[str, str]]] = [
        ("Dashboard", "Identity, version, CPU, memory, uptime", {"type": "route", "name": "dashboard"}),
        ("Menu browser", "Browse any RouterOS menu, read only", {"type": "route", "name": "menu"}),
        ("Terminal", "A console on the router", {"type": "route", "name": "terminal"}),
        ("Routers", "Saved routers", {"type": "route", "name": "routers"}),
        ("Changes", "Proposed changes, approvals and history", {"type": "route", "name": "changes"}),
        ("Settings", "Appearance, safety, providers", {"type": "route", "name": "settings"}),
    ]
    candidates += [(spec.title, spec.description, {"type": "table", "name": spec.name}) for spec in _specs()]
    hits: list[tuple[float, Hit]] = []
    for title, subtitle, target in candidates:
        if router_id is None and target["type"] in ("table",):
            continue
        score = _score(words, title, f"{title} {subtitle}".lower())
        if score is not None:
            hits.append((score + 20, Hit("view", title, subtitle, target)))
    hits.sort(key=lambda pair: -pair[0])
    return [hit for _, hit in hits[:limit]]


def _specs() -> Iterable[TableSpec]:
    return TABLES.values()


def _plain(value: Any) -> str:
    """A row value as a person reads it, not as Python prints it."""
    if isinstance(value, list):
        return ", ".join(str(item) for item in value)
    if isinstance(value, bool):
        return "yes" if value else "no"
    return str(value)


class LiveIndex:
    """The latest rows of each table, per router. Fed whenever a table is read."""

    def __init__(self) -> None:
        self._rows: dict[str, dict[str, list[dict[str, Any]]]] = {}
        self._lock = threading.Lock()

    def update(self, router_id: str, table: str, rows: list[dict[str, Any]]) -> None:
        with self._lock:
            self._rows.setdefault(router_id, {})[table] = rows

    def has(self, router_id: str) -> bool:
        return router_id in self._rows

    def forget(self, router_id: str) -> None:
        with self._lock:
            self._rows.pop(router_id, None)

    def search(self, router_id: str, query: str, limit: int = 12) -> list[Hit]:
        words = tokens(query)
        if not words:
            return []
        with self._lock:
            tables = {name: list(rows) for name, rows in self._rows.get(router_id, {}).items()}
        found: list[tuple[float, Hit]] = []
        for name, rows in tables.items():
            spec = TABLES.get(name)
            if spec is None:
                continue
            for row in rows:
                parts = [str(row.get(c.key, "")) for c in spec.columns if row.get(c.key) not in (None, "", [])]
                haystack = " ".join(parts).lower()
                title = str(
                    row.get("name")
                    or row.get("address")
                    or row.get("dst-address")
                    or row.get("comment")
                    or row.get("message")
                    or ""
                )
                score = _score(words, title, haystack)
                if score is None:
                    continue
                detail = ", ".join(
                    f"{c.title}: {_plain(row.get(c.key))}" for c in spec.columns[:4] if row.get(c.key) not in (None, "", [])
                )
                found.append(
                    (score, Hit("row", title or spec.title, f"{spec.title} · {detail}"[:160], {"type": "table", "name": name}))
                )
        found.sort(key=lambda pair: -pair[0])
        return [hit for _, hit in found[:limit]]
