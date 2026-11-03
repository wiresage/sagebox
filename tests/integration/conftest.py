"""Fixtures for tests that need the RouterOS lab (two CHR containers, see docs/development.md).

The lab is configured with environment variables and the tests skip themselves without them::

    SAGEBOX_LAB_A=127.0.0.1:2222   SAGEBOX_LAB_A_USER=admin   SAGEBOX_LAB_A_PASSWORD=...
    SAGEBOX_LAB_B=127.0.0.1:2223   SAGEBOX_LAB_B_USER=admin   SAGEBOX_LAB_B_PASSWORD=...
    SAGEBOX_LAB_ALLOW_WRITES=1     (lets the tests that change the router, always inside Safe Mode, run)

Never point these at a real router.
"""

from __future__ import annotations

import os
from collections.abc import Iterator

import pytest

from sagebox.routeros.session import RouterSession
from sagebox.routeros.transport import Endpoint, fetch_host_key


def lab_endpoint(name: str) -> Endpoint | None:
    address = os.environ.get(f"SAGEBOX_LAB_{name}")
    if not address:
        return None
    host, _, port = address.rpartition(":")
    _, fp = fetch_host_key(host, int(port))
    return Endpoint(
        host,
        int(port),
        os.environ.get(f"SAGEBOX_LAB_{name}_USER", "admin"),
        os.environ.get(f"SAGEBOX_LAB_{name}_PASSWORD", ""),
        fp,
    )


@pytest.fixture(scope="module", params=["A", "B"])
def lab_endpoint_fixture(request: pytest.FixtureRequest) -> Endpoint:
    endpoint = lab_endpoint(request.param)
    if endpoint is None:
        pytest.skip(f"SAGEBOX_LAB_{request.param} is not set")
    return endpoint


@pytest.fixture
def lab_session(lab_endpoint_fixture: Endpoint) -> Iterator[RouterSession]:
    session = RouterSession(lab_endpoint_fixture)
    yield session
    session.close()


@pytest.fixture
def lab_writes() -> None:
    if os.environ.get("SAGEBOX_LAB_ALLOW_WRITES") != "1":
        pytest.skip("SAGEBOX_LAB_ALLOW_WRITES=1 is needed for tests that change the lab router")


@pytest.fixture(scope="module")
def lab_a_endpoint() -> Endpoint:
    """Router A only, for tests that need one real router and not both."""
    endpoint = lab_endpoint("A")
    if endpoint is None:
        pytest.skip("SAGEBOX_LAB_A is not set")
    return endpoint
