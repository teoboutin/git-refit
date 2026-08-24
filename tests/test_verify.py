from __future__ import annotations

from git_refit import verify

from .fixture_repo import FixtureManifest


def test_matches_any_is_case_sensitive_and_crosses_slashes() -> None:
    assert verify.matches_any("data/archive.gz", ["*.gz"])
    assert verify.matches_any("a/b/c/d.png", ["*.png"])
    assert not verify.matches_any("img/photo.PNG", ["*.png"])
    assert not verify.matches_any("notes.txt", ["*.gz", "*.png"])
    assert not verify.matches_any("anything", [])


def test_raw_lfs_scan_on_unmigrated_fixture(fixture_repo: FixtureManifest) -> None:
    m = fixture_repo
    result = verify.find_raw_lfs_blobs(m.mirror, ["*.gz", "*.png"])
    raw_paths = {f.path for f in result.findings}
    assert set(m.raw_gz_paths) <= raw_paths
    assert m.tlpr_gz_path in raw_paths
    assert m.png_path in raw_paths
    assert m.case_trap_path not in raw_paths  # *.png must not match .PNG
    assert result.checked >= len(raw_paths)
    assert not result.ok


def test_raw_lfs_scan_empty_patterns(fixture_repo: FixtureManifest) -> None:
    result = verify.find_raw_lfs_blobs(fixture_repo.mirror, [])
    assert result.ok and result.checked == 0


def test_notebook_scan_on_unmigrated_fixture(fixture_repo: FixtureManifest) -> None:
    result = verify.find_notebooks_with_outputs(fixture_repo.mirror)
    assert not result.ok
    assert all(f.path == fixture_repo.notebook_path for f in result.findings)
    assert result.checked >= 2  # two historical notebook versions


def test_raw_lfs_scan_ignores_symlinks(fixture_repo: FixtureManifest) -> None:
    """A symlink's blob holds a target path, not file content: git-lfs never
    converts one, so it must not be reported as a straggler either."""
    m = fixture_repo
    result = verify.find_raw_lfs_blobs(m.mirror, ["*.gz", "*.png"])
    assert m.symlink_path not in {f.path for f in result.findings}
