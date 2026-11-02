"""The self-test's server checks, run in demo mode. The UI check passes only when the front end has been built."""

from __future__ import annotations

from sagebox import selftest
from sagebox.app import web_dir


def test_server_checks_pass() -> None:
    problems = {name: problem for name, problem in selftest.server_checks() if problem is not None}
    if (web_dir() / "index.html").is_file():
        assert problems == {}
    else:
        # in a source tree without `npm run build` only the UI check may fail
        assert set(problems) == {"the built UI is served"}, problems


def test_the_self_test_reports_failures(monkeypatch: object, capsys: object) -> None:
    import pytest

    mp = pytest.MonkeyPatch()
    try:
        mp.setattr(selftest, "server_checks", lambda: [("one", None), ("two", "boom")])
        assert selftest.run(window=False) == 1
        mp.setattr(selftest, "server_checks", lambda: [("one", None)])
        assert selftest.run(window=False) == 0
    finally:
        mp.undo()
