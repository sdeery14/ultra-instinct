"""The command-line skeleton (M0 issue 0.2, ADR-001 decision 1)."""

from importlib.metadata import version

import pytest

from ultra_instinct import __version__, cli


def test_version_prints_the_package_version_and_exits_zero(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(SystemExit) as exit_info:
        cli.main(["--version"])
    assert exit_info.value.code == 0
    assert capsys.readouterr().out.strip() == f"ultra-instinct {version('ultra-instinct')}"
    assert __version__ == version("ultra-instinct")


def test_help_exits_zero_and_names_the_commands(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exit_info:
        cli.main(["--help"])
    assert exit_info.value.code == 0
    out = capsys.readouterr().out
    assert "run" in out
    assert "doctor" in out
    assert "backup" in out


def test_doctor_says_it_is_not_implemented_and_exits_non_zero(
    capsys: pytest.CaptureFixture[str],
) -> None:
    # `run` is implemented now and is tested in tests/run/.
    assert cli.main(["doctor"]) != 0
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == "ultra-instinct doctor: not implemented yet\n"


def test_no_command_is_a_usage_error() -> None:
    with pytest.raises(SystemExit) as exit_info:
        cli.main([])
    assert exit_info.value.code == 2
