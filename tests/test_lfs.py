from __future__ import annotations

from pathlib import Path

from git_refit import filter_worker, gitutil, verify
from git_refit.stages import lfs as lfs_stage

from .fixture_repo import FixtureManifest

PATTERNS = ["*.gz", "*.png"]


def _prepared_mirror(m: FixtureManifest, name: str) -> Path:
    """Work mirror with refs normalized the way the pipeline does pre-LFS."""
    work = m.workdir / name
    gitutil.run_git(None, "clone", "--mirror", str(m.mirror), str(work))
    for ref in gitutil.git_out(
        work, "for-each-ref", "--format=%(refname)", "refs/replace", "refs/tlpr"
    ).splitlines():
        gitutil.run_git(work, "update-ref", "-d", ref)
    return work


def test_migrate_lfs(fixture_repo: FixtureManifest) -> None:
    m = fixture_repo
    work = _prepared_mirror(m, "lfswork.git")
    old_head = gitutil.git_out(work, "rev-parse", "refs/heads/main")

    result = lfs_stage.migrate_lfs(work, PATTERNS)

    assert verify.find_raw_lfs_blobs(work, PATTERNS).ok
    assert result.tracked_versions > 0
    # case trap untouched: *.png does not cover img/photo.PNG
    blobs = {b.path: b for b in gitutil.iter_blobs(work)}
    assert not gitutil.is_lfs_pointer(
        gitutil.read_blob_prefix(work, blobs[m.case_trap_path].sha, 64)
    )
    # LFS objects were stored locally
    assert any((Path(work) / "lfs" / "objects").rglob("*"))
    # composed-map inputs: at least the two lfs passes, old head is mapped
    assert result.maps
    assert old_head in result.maps[0]


def test_migrate_lfs_noop_without_patterns(fixture_repo: FixtureManifest) -> None:
    work = _prepared_mirror(fixture_repo, "noop.git")
    result = lfs_stage.migrate_lfs(work, [])
    assert result.tracked_versions == 0 and result.maps == []


def test_straggler_force_convert(fixture_repo: FixtureManifest) -> None:
    """The sweep machinery converts arbitrary raw blobs to pointers."""
    m = fixture_repo
    work = _prepared_mirror(m, "sweep.git")
    raw = verify.find_raw_lfs_blobs(work, ["*.gz"])
    assert raw.findings
    objdir = Path(work) / "lfs" / "objects"
    stats = filter_worker.run_filter(work, raw_ids=[f.sha for f in raw.findings], lfs_objdir=objdir)
    assert stats["pointers_written"] >= len({f.sha for f in raw.findings})
    assert verify.find_raw_lfs_blobs(work, ["*.gz"]).ok


def test_migrate_lfs_leaves_symlinks_intact(fixture_repo: FixtureManifest) -> None:
    m = fixture_repo
    work = _prepared_mirror(m, "symlinkwork.git")

    lfs_stage.migrate_lfs(work, PATTERNS)

    mode, _, sha = gitutil.git_out(work, "ls-tree", "main", "--", m.symlink_path).split()[:3]
    assert mode == "120000"
    assert gitutil.read_blob(work, sha) == m.symlink_target.encode()
