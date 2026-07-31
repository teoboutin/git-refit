from __future__ import annotations

from click.testing import CliRunner

from git_refit import analyze
from git_refit.cli import main
from .fixture_repo import FixtureManifest


def test_largest_blobs(fixture_repo: FixtureManifest) -> None:
    top = analyze.largest_blobs(fixture_repo.mirror, top=3)
    assert len(top) == 3
    assert top[0].path == fixture_repo.big_path
    assert top[0].size == 100_000
    assert top[0].size >= top[1].size >= top[2].size


def test_human_size() -> None:
    assert analyze.human_size(500) == "500B"
    assert analyze.human_size(100 * 1024) == "100.0KiB"
    assert analyze.human_size(3 * 1024 ** 2) == "3.0MiB"


def test_analyze_cli(fixture_repo: FixtureManifest) -> None:
    result = CliRunner().invoke(main, ["analyze", str(fixture_repo.mirror), "-n", "5"])
    assert result.exit_code == 0
    assert fixture_repo.big_path in result.output
