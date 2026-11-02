"""MikroTik Neighbor Discovery Protocol (MNDP): finding routers on the local network.

Routers announce themselves on UDP port 5678 (broadcast, every minute by default) and answer a request sent to the same port.
A packet is a four byte header (two unknown bytes and a 16-bit sequence number) followed by TLVs: a 16-bit type and a 16-bit
length in network byte order, then the value. The layout follows the Wireshark dissector (``packet-mndp.c``); the types:

====  =============  ==========================================
1     MAC address    6 bytes (the address of the sending port)
5     identity       text
7     version        text, for example ``7.25 (stable)``
8     platform       text, ``MikroTik``
10    uptime         4 bytes, seconds, little endian
11    software id    text
12    board          text, the model
14    unpack         1 byte
15    IPv6 address   16 bytes
16    interface      text, the interface the packet left from
17    IPv4 address   4 bytes
====  =============  ==========================================

Only the IP layer is used here. Connecting by MAC address (what WinBox can do) is out of scope.
"""

from __future__ import annotations

import ipaddress
import socket
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Protocol

MNDP_PORT = 5678
REQUEST = b"\x00\x00\x00\x00"
HEADER_SIZE = 4

_TEXT = {5: "identity", 7: "version", 8: "platform", 11: "software_id", 12: "board", 16: "interface"}


@dataclass(frozen=True)
class Neighbor:
    mac: str
    identity: str = ""
    version: str = ""
    platform: str = ""
    board: str = ""
    software_id: str = ""
    interface: str = ""
    ipv4: str = ""
    ipv6: str = ""
    uptime_seconds: int | None = None
    source_ip: str = ""
    last_seen: float = field(default=0.0)

    @property
    def address(self) -> str:
        """The address to connect to: the announced IPv4 address, else the one the packet came from."""
        return self.ipv4 or self.source_ip

    def to_dict(self) -> dict[str, Any]:
        return {
            "mac": self.mac,
            "identity": self.identity,
            "version": self.version,
            "platform": self.platform,
            "board": self.board,
            "software_id": self.software_id,
            "interface": self.interface,
            "ipv4": self.ipv4,
            "ipv6": self.ipv6,
            "uptime_seconds": self.uptime_seconds,
            "address": self.address,
            "last_seen": self.last_seen,
        }


def _format_mac(raw: bytes) -> str:
    return ":".join(f"{b:02X}" for b in raw)


def parse_packet(data: bytes, source_ip: str = "", now: float | None = None) -> Neighbor | None:
    """Parse one MNDP packet. Returns None for anything that is not a well-formed announcement (it never raises)."""
    if len(data) < HEADER_SIZE + 4:
        return None
    offset = HEADER_SIZE
    values: dict[int, bytes] = {}
    while offset + 4 <= len(data):
        kind = int.from_bytes(data[offset : offset + 2], "big")
        length = int.from_bytes(data[offset + 2 : offset + 4], "big")
        value = data[offset + 4 : offset + 4 + length]
        if len(value) < length:
            return None  # truncated TLV
        values.setdefault(kind, value)
        offset += 4 + length
    mac = values.get(1)
    if mac is None or len(mac) != 6:
        return None
    text = {name: values[kind].decode("utf-8", errors="replace").strip("\x00") for kind, name in _TEXT.items() if kind in values}
    ipv4 = values.get(17)
    ipv6 = values.get(15)
    uptime = values.get(10)
    return Neighbor(
        mac=_format_mac(mac),
        ipv4=str(ipaddress.IPv4Address(ipv4)) if ipv4 is not None and len(ipv4) == 4 else "",
        ipv6=str(ipaddress.IPv6Address(ipv6)) if ipv6 is not None and len(ipv6) == 16 else "",
        uptime_seconds=int.from_bytes(uptime, "little") if uptime is not None and len(uptime) == 4 else None,
        source_ip=source_ip,
        last_seen=time.time() if now is None else now,
        **text,
    )


class Discovery(Protocol):
    """What the API needs from a neighbor source: the real listener, or the fake one in demo mode."""

    def start(self) -> None: ...

    def refresh(self) -> None: ...

    def neighbors(self) -> list[Neighbor]: ...

    @property
    def error(self) -> str | None: ...

    @property
    def listening(self) -> bool: ...


class MndpListener:
    def __init__(self, port: int = MNDP_PORT, max_age: float = 300.0) -> None:
        self._port = port
        self._max_age = max_age
        self._sock: socket.socket | None = None
        self._thread: threading.Thread | None = None
        self._stopping = threading.Event()
        self._found: dict[str, Neighbor] = {}
        self._lock = threading.Lock()
        self._error: str | None = None

    @property
    def error(self) -> str | None:
        return self._error

    @property
    def listening(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(self) -> None:
        """Bind the port and start listening. Idempotent; a failure (the port is taken, no network) is kept in ``error``."""
        if self.listening:
            return
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            if hasattr(socket, "SO_REUSEPORT"):
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            sock.bind(("0.0.0.0", self._port))
            sock.settimeout(1.0)
        except OSError as exc:
            self._error = f"Could not listen on UDP port {self._port}: {exc.strerror or exc}"
            return
        self._error = None
        self._sock = sock
        self._stopping.clear()
        self._thread = threading.Thread(target=self._run, name="sagebox-mndp", daemon=True)
        self._thread.start()
        self.refresh()

    def _run(self) -> None:
        sock = self._sock
        assert sock is not None
        while not self._stopping.is_set():
            try:
                data, (source, _port) = sock.recvfrom(2048)
            except TimeoutError:
                continue
            except OSError:
                return
            neighbor = parse_packet(data, source)
            if neighbor is not None:
                with self._lock:
                    self._found[neighbor.mac] = neighbor

    def refresh(self) -> None:
        """Ask every router on the network to announce itself now, as the WinBox Neighbors tab does."""
        if self._sock is None:
            return
        try:
            self._sock.sendto(REQUEST, ("255.255.255.255", self._port))
        except OSError as exc:
            self._error = f"Could not send the discovery request: {exc.strerror or exc}"

    def neighbors(self) -> list[Neighbor]:
        cutoff = time.time() - self._max_age
        with self._lock:
            self._found = {mac: n for mac, n in self._found.items() if n.last_seen >= cutoff}
            return sorted(self._found.values(), key=lambda n: (n.identity.casefold(), n.mac))

    def stop(self) -> None:
        self._stopping.set()
        if self._sock is not None:
            self._sock.close()
            self._sock = None
        if self._thread is not None:
            self._thread.join(2)
            self._thread = None


class FakeDiscovery:
    """Three sample neighbors for demo mode and tests."""

    def __init__(self) -> None:
        self._started = False

    def start(self) -> None:
        self._started = True

    def refresh(self) -> None:
        return None

    @property
    def error(self) -> str | None:
        return None

    @property
    def listening(self) -> bool:
        return self._started

    def neighbors(self) -> list[Neighbor]:
        now = time.time()
        sample = [
            Neighbor(
                "DC:2C:6E:00:00:01",
                "office-ap",
                "7.23.8 (long-term)",
                "MikroTik",
                "cAP ax",
                "ABCD-1234",
                "bridge",
                "192.168.88.2",
                "",
                864000,
                "192.168.88.2",
                now,
            ),
            Neighbor(
                "DC:2C:6E:00:00:02",
                "core-switch",
                "7.25 (stable)",
                "MikroTik",
                "CRS326-24G-2S+",
                "EFGH-5678",
                "ether1",
                "192.168.88.3",
                "",
                1209600,
                "192.168.88.3",
                now,
            ),
            Neighbor(
                "DC:2C:6E:00:00:03",
                "new-router",
                "7.21.4 (stable)",
                "MikroTik",
                "hEX S",
                "IJKL-9012",
                "ether2",
                "",
                "",
                120,
                "192.168.88.250",
                now,
            ),
        ]
        return sorted(sample, key=lambda n: (n.identity.casefold(), n.mac))
