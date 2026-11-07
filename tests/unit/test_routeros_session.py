"""RouterSession against an in-process SSH server: host key trust, authentication, JSON reads, errors, reconnecting."""

from __future__ import annotations

import json
import socket
from collections.abc import Iterator

import pytest

from sagebox.routeros import commands
from sagebox.routeros.errors import (
    AuthenticationFailed,
    CommandFailed,
    HostKeyMismatch,
    HostKeyUnknown,
    RouterConnectionError,
    UnsupportedRouterOS,
)
from sagebox.routeros.session import RouterSession, normalise_script
from sagebox.routeros.transport import Endpoint, _handshake_failure, decode_output, fetch_host_key, open_transport
from support.ssh_server import FakeSSHServer


@pytest.fixture
def server() -> Iterator[FakeSSHServer]:
    srv = FakeSSHServer()
    yield srv
    srv.stop()


def test_an_unpinned_host_key_is_reported_before_credentials_are_sent(server: FakeSSHServer) -> None:
    session = RouterSession(server.endpoint(pinned=None))
    with pytest.raises(HostKeyUnknown) as info:
        session.connect()
    assert info.value.fingerprint == server.fingerprint
    assert info.value.fingerprint.startswith("SHA256:")
    assert server.commands == []


def test_fetch_host_key_reads_the_key_without_logging_in(server: FakeSSHServer) -> None:
    key_type, fp = fetch_host_key(server.host, server.port)
    assert fp == server.fingerprint
    assert key_type.startswith("ecdsa")


def test_a_pinned_key_connects(server: FakeSSHServer) -> None:
    session = RouterSession(server.endpoint(pinned=server.fingerprint))
    session.connect()
    assert session.connected
    session.close()
    assert not session.connected


def test_a_changed_host_key_is_refused(server: FakeSSHServer) -> None:
    pinned = server.fingerprint
    server.rotate_host_key()
    with pytest.raises(HostKeyMismatch) as info:
        RouterSession(server.endpoint(pinned=pinned)).connect()
    assert info.value.expected == pinned
    assert info.value.actual == server.fingerprint


def test_a_wrong_password_is_an_authentication_error(server: FakeSSHServer) -> None:
    with pytest.raises(AuthenticationFailed):
        RouterSession(server.endpoint(pinned=server.fingerprint, password="wrong")).connect()


def test_nothing_listening_is_a_connection_error() -> None:
    srv = FakeSSHServer()
    endpoint = srv.endpoint(pinned="SHA256:x")
    srv.stop()
    with pytest.raises(RouterConnectionError):
        RouterSession(endpoint).connect()


def test_run_returns_what_the_router_printed(server: FakeSSHServer) -> None:
    server.replies["/system identity print"] = "name: lab\n"
    session = RouterSession(server.endpoint(pinned=server.fingerprint))
    assert session.run("/system identity print") == "name: lab\n"
    session.close()


def test_read_rows_parses_json_and_null_rows(server: FakeSSHServer) -> None:
    server.handler = lambda command: (
        json.dumps({"total": 2, "rows": [{"name": "a"}, {"name": "b"}]}) if "/interface" in command else '{"rows":null,"total":0}'
    )
    session = RouterSession(server.endpoint(pinned=server.fingerprint))
    result = session.read_rows("/interface", limit=1)
    assert result.total == 2
    assert [r["name"] for r in result.rows] == ["a", "b"]
    assert session.read_rows("/ip/dhcp-server/lease").rows == []
    assert server.commands[0] == commands.read_rows("/interface", limit=1)


def test_read_single_and_info(server: FakeSSHServer) -> None:
    def handler(command: str) -> str:
        if "/system/resource" in command:
            return json.dumps(
                {
                    "version": "7.25 (stable)",
                    "board-name": "CHR",
                    "architecture-name": "x86_64",
                    "uptime": "1h",
                    "cpu-load": 2,
                    "cpu-count": 4,
                    "total-memory": 100,
                    "free-memory": 50,
                    "total-hdd-space": 10,
                    "free-hdd-space": 5,
                }
            )
        return json.dumps({"name": "lab"})

    server.handler = handler
    session = RouterSession(server.endpoint(pinned=server.fingerprint))
    info = session.info()
    assert (info.identity, info.version, info.cpu_count, info.memory_used_percent) == ("lab", "7.25 (stable)", 4, 50)


def test_a_port_that_does_not_speak_ssh_is_a_connection_error_that_names_the_port() -> None:
    with socket.socket() as silent:  # accepts the connection and never sends a banner, as WinBox's port does to an SSH client
        silent.bind(("127.0.0.1", 0))
        silent.listen()
        port = silent.getsockname()[1]
        log: list[str] = []
        with pytest.raises(RouterConnectionError, match="did not answer as an SSH server"):
            open_transport(Endpoint("127.0.0.1", port, "admin", "x"), timeout=1.0, log=log)
    assert any("No SSH handshake" in line for line in log)
    assert "WinBox" in _handshake_failure(Endpoint("127.0.0.1", 8291, "admin"), RuntimeError("banner"))
    assert "WinBox" not in _handshake_failure(Endpoint("127.0.0.1", 2222, "admin"), RuntimeError("banner"))


def test_a_non_json_answer_is_a_command_failure(server: FakeSSHServer) -> None:
    server.handler = lambda command: "input does not match any value of interface"
    session = RouterSession(server.endpoint(pinned=server.fingerprint))
    with pytest.raises(CommandFailed, match="input does not match"):
        session.read_rows("/interface")


def test_a_router_without_serialize_is_unsupported(server: FakeSSHServer) -> None:
    server.handler = lambda command: "bad command name serialize (line 1 column 7)"
    session = RouterSession(server.endpoint(pinned=server.fingerprint))
    with pytest.raises(UnsupportedRouterOS):
        session.read_single("/system/resource")


def test_the_session_reconnects_after_the_connection_dropped(server: FakeSSHServer) -> None:
    server.replies["/system identity print"] = "name: lab\n"
    session = RouterSession(server.endpoint(pinned=server.fingerprint))
    assert session.run("/system identity print") == "name: lab\n"
    server.drop_connections()
    assert session.run("/system identity print") == "name: lab\n"
    session.close()


def test_upload_rejects_unsafe_file_names(server: FakeSSHServer) -> None:
    session = RouterSession(server.endpoint(pinned=server.fingerprint))
    for bad in ("../x.rsc", "a b.rsc", "x;y", ""):
        with pytest.raises(ValueError):
            session.upload_file(bad, b"x")
        with pytest.raises(ValueError):
            session.remove_file(bad)


def test_decode_output_falls_back_through_encodings() -> None:
    assert decode_output("åäö".encode()) == "åäö"
    assert decode_output("åäö".encode("cp1252")) == "åäö"
    assert decode_output(b"\x81abc") == "\x81abc"  # undefined in cp1252, still decodes as latin-1


def test_normalise_script() -> None:
    assert normalise_script("a\r\nb\r\n\r\n") == "a\nb\n"
    assert normalise_script("a") == "a\n"


def test_a_closed_port_says_nothing_is_listening_and_where_docker_keeps_ssh(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(*_args: object, **_kwargs: object) -> socket.socket:
        raise ConnectionRefusedError(10061, "No connection could be made because the target machine actively refused it")

    monkeypatch.setattr(socket, "create_connection", refuse)  # a real closed port takes seconds to be refused on Windows
    log: list[str] = []
    with pytest.raises(RouterConnectionError, match="Nothing is listening") as caught:
        open_transport(Endpoint("localhost", 22, "admin", "x"), log=log)
    assert "docker ps" in str(caught.value) and "localhost:22" in str(caught.value)
    assert any("The TCP connection failed" in line for line in log)
