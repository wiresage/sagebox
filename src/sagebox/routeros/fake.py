"""An in-memory RouterOS, for tests and ``sagebox serve --demo``.

It answers the same calls as a real session (:class:`sagebox.routeros.api.RouterAPI`) with sample data in the shape RouterOS
prints it, and it can run a small set of write commands inside a fake Safe Mode that commits or reverts. It is not a RouterOS
emulator: unknown commands fail the way RouterOS reports a bad command name. Documentation addresses (192.0.2.0/24,
198.51.100.0/24) stand for the outside.
"""

from __future__ import annotations

import copy
import math
import re
import shlex
import threading
import time
from collections.abc import Mapping
from typing import Any

from sagebox.routeros.commands import WhereValue
from sagebox.routeros.errors import CommandFailed
from sagebox.routeros.importer import ImportProblem, ImportReport
from sagebox.routeros.models import RouterInfo, RowsResult

_FAKE_VERSION = "7.25 (stable)"
_ID = re.compile(r"^\*[0-9A-F]+$")


def _sample_tables() -> dict[str, list[dict[str, Any]]]:
    def iface(n: int, name: str, kind: str, mac: str, running: bool = True, comment: str = "") -> dict[str, Any]:
        return {
            ".id": f"*{n:X}",
            "name": name,
            "type": kind,
            "running": running,
            "disabled": False,
            "mtu": 1500,
            "actual-mtu": 1500,
            "mac-address": mac,
            "rx-byte": 1_000_000 * n + 123_456,
            "tx-byte": 800_000 * n + 654_321,
            "comment": comment,
        }

    return {
        "/interface": [
            iface(1, "ether1", "ether", "52:54:00:12:34:56", comment="WAN"),
            iface(2, "ether2", "ether", "52:54:00:12:34:57", comment="LAN uplink"),
            iface(3, "ether3", "ether", "52:54:00:12:34:58", running=False),
            iface(4, "bridge-lan", "bridge", "52:54:00:12:34:59", comment="LAN"),
        ],
        "/interface/vlan": [],
        "/ip/address": [
            {
                ".id": "*1",
                "address": "192.0.2.2/30",
                "network": "192.0.2.0",
                "interface": "ether1",
                "disabled": False,
                "dynamic": False,
                "invalid": False,
                "comment": "WAN",
            },
            {
                ".id": "*2",
                "address": "192.168.88.1/24",
                "network": "192.168.88.0",
                "interface": "bridge-lan",
                "disabled": False,
                "dynamic": False,
                "invalid": False,
                "comment": "LAN gateway",
            },
        ],
        "/ip/route": [
            {
                ".id": "*10",
                "dst-address": "0.0.0.0/0",
                "gateway": "192.0.2.1",
                "distance": 1,
                "routing-table": "main",
                "active": True,
                "dynamic": False,
                "comment": "default",
            },
            {
                ".id": "*11",
                "dst-address": "192.0.2.0/30",
                "gateway": "ether1",
                "distance": 0,
                "routing-table": "main",
                "active": True,
                "dynamic": True,
                "comment": "",
            },
            {
                ".id": "*12",
                "dst-address": "192.168.88.0/24",
                "gateway": "bridge-lan",
                "distance": 0,
                "routing-table": "main",
                "active": True,
                "dynamic": True,
                "comment": "",
            },
        ],
        "/ip/firewall/filter": [
            {
                ".id": "*1",
                "chain": "input",
                "action": "accept",
                "connection-state": "established,related",
                "disabled": False,
                "bytes": 482_113,
                "packets": 3011,
                "comment": "accept established",
            },
            {
                ".id": "*2",
                "chain": "input",
                "action": "drop",
                "connection-state": "invalid",
                "disabled": False,
                "bytes": 0,
                "packets": 0,
                "comment": "drop invalid",
            },
            {
                ".id": "*3",
                "chain": "input",
                "action": "accept",
                "protocol": "tcp",
                "dst-port": "22",
                "in-interface": "bridge-lan",
                "disabled": False,
                "bytes": 9_021,
                "packets": 88,
                "comment": "SSH from LAN",
            },
            {
                ".id": "*4",
                "chain": "input",
                "action": "drop",
                "in-interface": "ether1",
                "disabled": False,
                "bytes": 15_400,
                "packets": 210,
                "comment": "drop everything else from WAN",
            },
        ],
        "/ip/firewall/nat": [
            {
                ".id": "*1",
                "chain": "srcnat",
                "action": "masquerade",
                "out-interface": "ether1",
                "disabled": False,
                "bytes": 1_204_330,
                "packets": 9_100,
                "comment": "masquerade",
            },
        ],
        "/ip/dhcp-server/lease": [
            {
                ".id": "*1",
                "address": "192.168.88.10",
                "mac-address": "AA:BB:CC:00:00:10",
                "host-name": "laptop",
                "server": "dhcp-lan",
                "status": "bound",
                "expires-after": "9m41s",
                "dynamic": True,
                "comment": "",
            },
            {
                ".id": "*2",
                "address": "192.168.88.11",
                "mac-address": "AA:BB:CC:00:00:11",
                "host-name": "printer",
                "server": "dhcp-lan",
                "status": "bound",
                "expires-after": "7m12s",
                "dynamic": False,
                "comment": "office printer",
            },
            {
                ".id": "*3",
                "address": "192.168.88.12",
                "mac-address": "AA:BB:CC:00:00:12",
                "host-name": "phone",
                "server": "dhcp-lan",
                "status": "waiting",
                "expires-after": "",
                "dynamic": True,
                "comment": "",
            },
        ],
        "/log": [
            {".id": f"*{i:X}", "time": f"2026-11-02 08:{i:02d}:00", "topics": topics, "message": message}
            for i, (topics, message) in enumerate(
                [
                    (["system", "info"], "router rebooted"),
                    (["interface", "info"], "ether1 link up (speed 1G, full duplex)"),
                    (["dhcp", "info"], "dhcp-lan assigned 192.168.88.10 to AA:BB:CC:00:00:10"),
                    (["system", "info", "account"], "user admin logged in from 192.168.88.10 via ssh"),
                    (
                        ["firewall", "info"],
                        "input: in:ether1 out:(unknown 0), src-mac 00:11:22:33:44:55, proto TCP (SYN), 198.51.100.7:51514->192.0.2.2:23, len 60",
                    ),
                    (["interface", "info"], "ether3 link down"),
                ]
            )
        ],
    }


def _tokens(line: str) -> list[str]:
    try:
        return shlex.split(line, posix=True)
    except ValueError as exc:
        raise CommandFailed(f"syntax error: {exc}") from exc


def _arguments(tokens: list[str]) -> dict[str, str]:
    args: dict[str, str] = {}
    for token in tokens:
        key, sep, value = token.partition("=")
        if not sep:
            raise CommandFailed(f"expected end of command (found {token!r})")
        args[key] = value
    return args


class FakeRouter:
    def __init__(self, identity: str = "demo-router") -> None:
        self._lock = threading.RLock()
        self._started = time.monotonic()
        self.identity = identity
        self.tables = _sample_tables()
        self.files: dict[str, str] = {}
        self._next_id = 100

    # RouterAPI ------------------------------------------------------------------------------------------------------

    def connect(self) -> None:
        return None

    def close(self) -> None:
        return None

    def info(self) -> RouterInfo:
        elapsed = time.monotonic() - self._started
        seconds = 3 * 86400 + 4 * 3600 + 5 * 60 + int(elapsed)
        return RouterInfo(
            identity=self.identity,
            version=_FAKE_VERSION,
            board_name="CHR (demo)",
            architecture="x86_64",
            uptime=f"{seconds // 86400}d{seconds % 86400 // 3600}h{seconds % 3600 // 60}m{seconds % 60}s",
            cpu_load=int(8 + 6 * math.sin(elapsed / 3)),
            cpu_count=2,
            total_memory=1024 * 1024 * 1024,
            free_memory=int(700 * 1024 * 1024 + 20 * 1024 * 1024 * math.sin(elapsed / 7)),
            total_disk=128 * 1024 * 1024,
            free_disk=96 * 1024 * 1024,
        )

    def read_rows(
        self,
        menu: str,
        *,
        where: Mapping[str, WhereValue] | None = None,
        limit: int | None = None,
        tail: bool = False,
    ) -> RowsResult:
        if menu == "/system/resource/cpu":
            load = self.info().cpu_load
            cores = [{"cpu": f"cpu{n}", "load": max(load + 3 * n - 2, 0), "irq": 0, "disk": 0} for n in range(2)]
            return RowsResult(total=len(cores), rows=cores)
        with self._lock:
            if menu not in self.tables:
                raise CommandFailed(f"bad command name {menu.strip('/').split('/')[-1]} (line 1 column 1)")
            rows = copy.deepcopy(self.tables[menu])
        for key, value in (where or {}).items():
            rows = [r for r in rows if _loosely_equal(r.get(key), value)]
        total = len(rows)
        if limit is not None:
            rows = rows[-limit:] if tail else rows[:limit]
        return RowsResult(total=total, rows=rows)

    def read_single(self, menu: str) -> dict[str, Any]:
        if menu == "/system/identity":
            return {"name": self.identity}
        if menu == "/system/resource":
            info = self.info()
            return {
                "version": info.version,
                "board-name": info.board_name,
                "architecture-name": info.architecture,
                "uptime": info.uptime,
                "cpu-load": info.cpu_load,
                "cpu-count": info.cpu_count,
                "total-memory": info.total_memory,
                "free-memory": info.free_memory,
                "total-hdd-space": info.total_disk,
                "free-hdd-space": info.free_disk,
                "cpu-frequency": 1400,
                "bad-blocks": 0,
                "write-sect-total": 12_408,
            }
        if menu == "/ip/firewall/connection/tracking":
            return {"total-entries": 128, "max-entries": 65_536}
        raise CommandFailed(f"bad command name {menu.strip('/').split('/')[-1]} (line 1 column 1)")

    def read_plain(self, menu: str) -> list[dict[str, Any]]:
        if menu == "/system/health":
            return [{"name": "cpu-temperature", "value": 46, "type": "C"}, {"name": "voltage", "value": 24, "type": "V"}]
        return [self.read_single(menu)]

    def monitor_all_traffic(self) -> list[dict[str, Any]]:
        with self._lock:
            names = [r["name"] for r in self.tables["/interface"] if r.get("running")]
        return [self.monitor_traffic(name) for name in names]

    def monitor_traffic(self, interface: str) -> dict[str, Any]:
        with self._lock:
            names = [r["name"] for r in self.tables["/interface"]]
        if interface not in names:
            raise CommandFailed("input does not match any value of interface")
        phase = names.index(interface)
        t = time.monotonic() - self._started
        rx = int(2_000_000 * (1.2 + math.sin(t / 5 + phase)) + 40_000 * math.sin(t * 3))
        tx = int(900_000 * (1.2 + math.cos(t / 6 + phase)))
        return {"name": interface, "rx-bits-per-second": max(rx, 0), "tx-bits-per-second": max(tx, 0)}

    def run(self, command: str, timeout: float | None = None) -> str:
        match = re.fullmatch(r"/file remove (\S+)", command.strip())
        if match:
            self.files.pop(match.group(1), None)
            return ""
        raise CommandFailed("The demo router only supports a few commands.")

    def upload_file(self, name: str, data: bytes) -> None:
        self.files[name] = data.decode("utf-8")

    def remove_file(self, name: str) -> None:
        self.files.pop(name, None)

    def check_script(self, text: str) -> ImportReport:
        problems: list[ImportProblem] = []
        for number, statement in _statements(text):
            try:
                _resolve(_split(statement)[0])
            except CommandFailed as exc:
                problems.append(ImportProblem(exc.message, number, 1))
        return ImportReport(ok=not problems, problems=problems)

    def open_safe_mode(self) -> FakeSafeMode:
        return FakeSafeMode(self)

    def open_terminal(self, cols: int = 120, rows: int = 32) -> FakeTerminal:
        return FakeTerminal(self.identity)

    # used by the fake safe mode ---------------------------------------------------------------------------------------

    def snapshot(self) -> tuple[str, dict[str, list[dict[str, Any]]]]:
        with self._lock:
            return self.identity, copy.deepcopy(self.tables)

    def restore(self, state: tuple[str, dict[str, list[dict[str, Any]]]]) -> None:
        with self._lock:
            self.identity, self.tables = state[0], copy.deepcopy(state[1])

    def execute(self, statement: str) -> None:
        words, args = _split(statement)
        handler = _resolve(words)
        with self._lock:
            getattr(self, handler)(args)

    def _set_identity(self, args: dict[str, str]) -> None:
        self.identity = args.get("name", self.identity)

    def _new_id(self) -> str:
        self._next_id += 1
        return f"*{self._next_id:X}"

    def _add_vlan(self, args: dict[str, str]) -> None:
        for required in ("name", "vlan-id", "interface"):
            if required not in args:
                raise CommandFailed(f"failure: missing value(s) of argument(s) {required}")
        names = [r["name"] for r in self.tables["/interface"]]
        if args["interface"] not in names:
            raise CommandFailed("input does not match any value of interface")
        if args["name"] in names:
            raise CommandFailed("failure: already have interface with such name")
        entry = {
            "name": args["name"],
            "vlan-id": int(args["vlan-id"]),
            "interface": args["interface"],
            "comment": args.get("comment", ""),
        }
        self.tables["/interface/vlan"].append({".id": self._new_id(), **entry})
        self.tables["/interface"].append(
            {
                ".id": self._new_id(),
                "name": args["name"],
                "type": "vlan",
                "running": True,
                "disabled": False,
                "mtu": 1500,
                "actual-mtu": 1500,
                "mac-address": "52:54:00:12:34:56",
                "rx-byte": 0,
                "tx-byte": 0,
                "comment": args.get("comment", ""),
            }
        )

    def _add_address(self, args: dict[str, str]) -> None:
        if "address" not in args or "interface" not in args:
            raise CommandFailed("failure: missing value(s) of argument(s) address interface")
        if args["interface"] not in [r["name"] for r in self.tables["/interface"]]:
            raise CommandFailed("input does not match any value of interface")
        network = args["address"].split("/")[0].rsplit(".", 1)[0] + ".0"
        self.tables["/ip/address"].append(
            {
                ".id": self._new_id(),
                "address": args["address"],
                "network": network,
                "interface": args["interface"],
                "disabled": False,
                "dynamic": False,
                "invalid": False,
                "comment": args.get("comment", ""),
            }
        )

    def _add_filter(self, args: dict[str, str]) -> None:
        if "chain" not in args:
            raise CommandFailed("failure: missing value(s) of argument(s) chain")
        self.tables["/ip/firewall/filter"].append({".id": self._new_id(), "disabled": False, "bytes": 0, "packets": 0, **args})


def _loosely_equal(actual: Any, wanted: WhereValue) -> bool:
    if isinstance(wanted, bool):
        return bool(actual) is wanted
    return str(actual) == str(wanted)


def _statements(text: str) -> list[tuple[int, str]]:
    """Logical lines of a script as (first line number, text): blank lines and comments dropped, ``\\`` continuations joined."""
    result: list[tuple[int, str]] = []
    pending = ""
    start = 0
    for number, raw in enumerate(text.replace("\r\n", "\n").split("\n"), start=1):
        line = raw.rstrip()
        if not pending and (not line.strip() or line.lstrip().startswith("#")):
            continue
        if not pending:
            start = number
        if line.endswith("\\"):
            pending += line[:-1]
            continue
        result.append((start, (pending + line).strip()))
        pending = ""
    if pending:
        result.append((start, pending.strip()))
    return result


_HANDLERS = {
    ("interface", "vlan", "add"): "_add_vlan",
    ("ip", "address", "add"): "_add_address",
    ("ip", "firewall", "filter", "add"): "_add_filter",
    ("system", "identity", "set"): "_set_identity",
}


def _split(statement: str) -> tuple[tuple[str, ...], dict[str, str]]:
    """``/interface vlan add name=x`` and ``/interface/vlan/add name=x`` both become (("interface", "vlan", "add"), {...})."""
    tokens = _tokens(statement)
    if not tokens or not tokens[0].startswith("/"):
        raise CommandFailed(f"bad command name {tokens[0] if tokens else ''} (line 1 column 1)")
    words = tokens[0].strip("/").split("/")
    index = 1
    while index < len(tokens) and "=" not in tokens[index]:
        words.append(tokens[index])
        index += 1
    return tuple(words), _arguments(tokens[index:])


def _resolve(words: tuple[str, ...]) -> str:
    try:
        return _HANDLERS[words]
    except KeyError:
        raise CommandFailed(f"bad command name {words[-1] if words else ''} (line 1 column 1)") from None


class FakeSafeMode:
    def __init__(self, router: FakeRouter) -> None:
        self._router = router
        self._state = router.snapshot()
        self.active = True

    def import_script(self, file_name: str, timeout: float = 0.0) -> ImportReport:
        text = self._router.files.get(file_name)
        if text is None:
            return ImportReport(ok=False, problems=[ImportProblem(f"no such file ({file_name})")])
        last = 0
        for number, statement in _statements(text):
            last = number
            try:
                self._router.execute(statement)
            except CommandFailed as exc:
                return ImportReport(ok=False, problems=[ImportProblem(exc.message, number)], lines_run=last)
        return ImportReport(ok=True, lines_run=last)

    def commit(self) -> None:
        self.active = False

    def rollback(self) -> None:
        if self.active:
            self._router.restore(self._state)
        self.active = False

    def close(self) -> None:
        self.rollback()


class FakeTerminal:
    """Echoes what is typed and answers a handful of commands, enough to see the terminal view work."""

    def __init__(self, identity: str) -> None:
        self._identity = identity
        self._pending: list[bytes] = [f"\r\n  MikroTik RouterOS 7.25 (demo)\r\n\r\n[admin@{identity}] > ".encode()]
        self._line = ""
        self.closed = False

    def read(self) -> bytes | None:
        if self._pending:
            return self._pending.pop(0)
        if self.closed:
            return None
        time.sleep(0.05)
        return b""

    def write(self, data: bytes) -> None:
        for char in data.decode("utf-8", errors="replace"):
            if char in "\r\n":
                answer = f"\r\n(demo router: {self._line.strip()!r} is not run)\r\n" if self._line.strip() else "\r\n"
                self._pending.append((answer + f"[admin@{self._identity}] > ").encode())
                self._line = ""
            elif char == "\x7f":
                if self._line:
                    self._line = self._line[:-1]
                    self._pending.append(b"\b \b")
            else:
                self._line += char
                self._pending.append(char.encode())

    def resize(self, cols: int, rows: int) -> None:
        return None

    def close(self) -> None:
        self.closed = True
