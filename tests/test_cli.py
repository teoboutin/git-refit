from __future__ import annotations

from click.testing import CliRunner

from git_refit.cli import main


def test_version() -> None:
    result = CliRunner().invoke(main, ["--version"])
    assert result.exit_code == 0
    assert "git-refit" in result.output
    assert "0.1.0" in result.output


def test_short_help_flag() -> None:
    for args in (["-h"], ["run", "-h"], ["publish", "-h"]):
        result = CliRunner().invoke(main, args)
        assert result.exit_code == 0, args
        assert "Usage:" in result.output
