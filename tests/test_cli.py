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


def test_install_bash_completion_with_framework(tmp_path, monkeypatch) -> None:
    import git_refit.cli as cli_mod

    framework = tmp_path / "bash_completion"
    framework.write_text("# stand-in for the bash-completion framework\n")
    monkeypatch.setattr(cli_mod, "_BASH_COMPLETION_FRAMEWORK", framework)
    env = {"HOME": str(tmp_path), "XDG_DATA_HOME": str(tmp_path / "xdg")}

    result = CliRunner().invoke(main, ["install-bash-completion"], env=env)

    assert result.exit_code == 0, result.output
    dest = tmp_path / "xdg" / "bash-completion" / "completions" / "git-refit"
    script = dest.read_text()
    assert "_git_refit_completion" in script
    assert "_GIT_REFIT_COMPLETE=bash_complete" in script
    # framework auto-loads the file: .bashrc must NOT be touched
    assert not (tmp_path / ".bashrc").exists()


def test_install_bash_completion_without_framework(tmp_path, monkeypatch) -> None:
    import git_refit.cli as cli_mod

    monkeypatch.setattr(cli_mod, "_BASH_COMPLETION_FRAMEWORK", tmp_path / "absent")
    env = {"HOME": str(tmp_path), "XDG_DATA_HOME": str(tmp_path / "xdg")}

    first = CliRunner().invoke(main, ["install-bash-completion"], env=env)
    assert first.exit_code == 0, first.output
    bashrc = (tmp_path / ".bashrc").read_text()
    assert "git-refit install-bash-completion" in bashrc  # marker comment

    # idempotent: running again must not duplicate the source line
    second = CliRunner().invoke(main, ["install-bash-completion"], env=env)
    assert second.exit_code == 0, second.output
    assert (tmp_path / ".bashrc").read_text() == bashrc
