from __future__ import annotations

from git_refit import gitutil
from git_refit.stages import repack as repack_stage

from .fixture_repo import FixtureManifest


def test_repack_packs_loose_objects(fixture_repo: FixtureManifest) -> None:
    work = fixture_repo.workdir / "rp.git"
    gitutil.run_git(None, "clone", "--mirror", str(fixture_repo.mirror), str(work))
    repack_stage.repack(work)
    stats = gitutil.object_stats(work)
    assert stats["count"] == 0  # no loose objects remain


def test_size_report(fixture_repo: FixtureManifest) -> None:
    report = repack_stage.size_report(fixture_repo.mirror)
    assert report["disk_bytes"] > 0
    assert "count" in report["count_objects"]
