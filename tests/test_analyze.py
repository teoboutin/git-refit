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
    assert analyze.human_size(3 * 1024**2) == "3.0MiB"


def test_analyze_cli(fixture_repo: FixtureManifest) -> None:
    result = CliRunner().invoke(main, ["analyze", str(fixture_repo.mirror), "-n", "5"])
    assert result.exit_code == 0
    assert fixture_repo.big_path in result.output


def test_tip_lfs_payload_unmigrated(fixture_repo: FixtureManifest) -> None:
    # no pointers anywhere yet -> zero payload
    assert analyze.tip_lfs_payload(fixture_repo.mirror, "main") == (0, 0)


def test_tip_lfs_payload_and_clone_cost(fixture_repo: FixtureManifest) -> None:
    from git_refit import gitutil
    from git_refit.stages import lfs as lfs_stage

    m = fixture_repo
    work = m.workdir / "cc.git"
    gitutil.run_git(None, "clone", "--mirror", str(m.mirror), str(work))
    for ref in gitutil.git_out(
        work, "for-each-ref", "--format=%(refname)", "refs/replace", "refs/tlpr"
    ).splitlines():
        gitutil.run_git(work, "update-ref", "-d", ref)
    lfs_stage.migrate_lfs(work, ["*.gz", "*.png"])
    # pack the repo first, as the pipeline does — size-pack is 0 on a
    # freshly hardlinked local clone with only loose objects
    gitutil.run_git(work, "gc", "--prune=now")

    count, total = analyze.tip_lfs_payload(work, "main")
    # unique LFS objects at tip: archive.gz (2002 B), tracked_raw.gz (2002 B),
    # logo.png (1006 B); photo.PNG stays raw (case-sensitive patterns)
    assert count == 3
    assert total == 2002 + 2002 + 1006

    cost = analyze.clone_cost(work, ["main", "no-such-branch"])
    assert cost["pack_bytes"] > 0
    assert cost["branches"]["main"]["lfs_files"] == 3
    assert cost["branches"]["main"]["lfs_bytes"] == total
    assert cost["branches"]["main"]["clone_bytes"] == cost["pack_bytes"] + total
    assert cost["branches"]["no-such-branch"] is None

    # empty branch list -> the default branch (HEAD)
    assert "main" in analyze.clone_cost(work)["branches"]
