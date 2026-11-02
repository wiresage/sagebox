"""MNDP parsing and listening. The packets are built from the documented layout (Wireshark's packet-mndp.c); the lab's CHR
containers use QEMU user-mode networking and never send MNDP, so no real capture exists yet."""

from __future__ import annotations

import random
import socket
import time

from sagebox.routeros.mndp import FakeDiscovery, MndpListener, Neighbor, parse_packet


def tlv(kind: int, value: bytes) -> bytes:
    return kind.to_bytes(2, "big") + len(value).to_bytes(2, "big") + value


def announcement(**overrides: bytes) -> bytes:
    parts = {
        1: bytes.fromhex("dc2c6e000001"),
        5: b"office-ap",
        7: b"7.23.8 (long-term)",
        8: b"MikroTik",
        10: (864000).to_bytes(4, "little"),
        11: b"ABCD-1234",
        12: b"cAP ax",
        14: b"\x01",
        16: b"bridge",
        17: bytes([192, 168, 88, 2]),
    }
    for key, value in overrides.items():
        parts[int(key.removeprefix("t"))] = value
    return b"\x00\x00\x00\x07" + b"".join(tlv(k, v) for k, v in sorted(parts.items()))


def test_a_full_announcement() -> None:
    neighbor = parse_packet(announcement(), "192.168.88.2", now=100.0)
    assert neighbor == Neighbor(
        mac="DC:2C:6E:00:00:01",
        identity="office-ap",
        version="7.23.8 (long-term)",
        platform="MikroTik",
        board="cAP ax",
        software_id="ABCD-1234",
        interface="bridge",
        ipv4="192.168.88.2",
        ipv6="",
        uptime_seconds=864000,
        source_ip="192.168.88.2",
        last_seen=100.0,
    )
    assert neighbor.address == "192.168.88.2"


def test_address_falls_back_to_the_source() -> None:
    packet = b"\x00\x00\x00\x01" + tlv(1, bytes.fromhex("dc2c6e000002")) + tlv(5, b"x")
    neighbor = parse_packet(packet, "10.1.1.9")
    assert neighbor is not None
    assert neighbor.ipv4 == ""
    assert neighbor.address == "10.1.1.9"
    assert neighbor.uptime_seconds is None


def test_ipv6_and_odd_text() -> None:
    ipv6 = bytes.fromhex("fe800000000000000000000000000001")
    neighbor = parse_packet(announcement(t15=ipv6, t5="café ü".encode("latin-1")), "")
    assert neighbor is not None
    assert neighbor.ipv6 == "fe80::1"
    assert "�" in neighbor.identity  # invalid UTF-8 is replaced, never raised


def test_the_discovery_request_and_junk_are_not_neighbors() -> None:
    assert parse_packet(b"\x00\x00\x00\x00") is None
    assert parse_packet(b"") is None
    assert parse_packet(b"\x00" * 8) is None  # a TLV of length 0 and no MAC
    assert parse_packet(b"\x00\x00\x00\x01" + tlv(5, b"no mac here")) is None
    assert parse_packet(b"\x00\x00\x00\x01" + tlv(1, b"\x01\x02")) is None  # a MAC must be 6 bytes


def test_a_truncated_tlv_is_rejected() -> None:
    packet = announcement()
    assert parse_packet(packet[:-3]) is None


def test_random_bytes_never_raise() -> None:
    rng = random.Random(7)
    for _ in range(2000):
        blob = bytes(rng.randrange(256) for _ in range(rng.randrange(0, 80)))
        parse_packet(blob, "1.2.3.4")
    valid = announcement()
    for _ in range(500):
        mutated = bytearray(valid)
        for _ in range(rng.randrange(1, 6)):
            mutated[rng.randrange(len(mutated))] = rng.randrange(256)
        parse_packet(bytes(mutated))


def free_udp_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def test_the_listener_collects_announcements() -> None:
    port = free_udp_port()
    listener = MndpListener(port=port)
    listener.start()
    try:
        assert listener.listening, listener.error
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sender:
            sender.sendto(announcement(), ("127.0.0.1", port))
            sender.sendto(b"garbage", ("127.0.0.1", port))
            sender.sendto(announcement(t1=bytes.fromhex("dc2c6e000009"), t5=b"another"), ("127.0.0.1", port))
        found: list[Neighbor] = []
        for _ in range(50):
            found = listener.neighbors()
            if len(found) >= 2:
                break
            time.sleep(0.1)
        assert [n.identity for n in found] == ["another", "office-ap"]  # sorted by identity
        assert found[1].source_ip == "127.0.0.1"
    finally:
        listener.stop()
    assert not listener.listening


def test_the_listener_forgets_old_neighbors() -> None:
    port = free_udp_port()
    listener = MndpListener(port=port, max_age=0.0)
    listener.start()
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sender:
            sender.sendto(announcement(), ("127.0.0.1", port))
        time.sleep(0.5)
        assert listener.neighbors() == []
    finally:
        listener.stop()


def test_a_taken_port_is_reported_not_raised() -> None:
    holder = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        # no SO_REUSEADDR here, so on Windows the port is exclusively held; elsewhere the listener may share it
        holder.bind(("0.0.0.0", 0))
        port = int(holder.getsockname()[1])
        listener = MndpListener(port=port)
        listener.start()
        assert listener.listening or listener.error
        listener.stop()
    finally:
        holder.close()


def test_the_fake_discovery() -> None:
    fake = FakeDiscovery()
    assert not fake.listening
    fake.start()
    assert fake.listening
    assert len(fake.neighbors()) == 3
    assert fake.error is None
