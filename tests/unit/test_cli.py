import pytest

import sagebox
from sagebox.__main__ import main


def test_version_is_a_string() -> None:
    assert isinstance(sagebox.__version__, str)
    assert sagebox.__version__


def test_version_flag_prints_the_version(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exit_info:
        main(["--version"])
    assert exit_info.value.code == 0
    assert capsys.readouterr().out.strip() == f"sagebox {sagebox.__version__}"
