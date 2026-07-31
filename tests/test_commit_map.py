from __future__ import annotations

from pathlib import Path

from git_refit import commit_map, gitutil
from .fixture_repo import FixtureManifest


def _lfs_work_mirror(m: FixtureManifest) -> Path:
    work = m.workdir / "cmwork.git"
    gitutil.run_git(None, "clone", "--mirror", str(m.mirror), str(work))
    # replace refs would perturb traversal; the pipeline removes them before
    # this point, so do the same here
    for ref in gitutil.git_out(work, "for-each-ref", "--format=%(refname)",
                               "refs/replace", "refs/tlpr").splitlines():
        gitutil.run_git(work, "update-ref", "-d", ref)
    return work


def test_graph_map_across_lfs_migrate(fixture_repo: FixtureManifest) -> None:
    work = _lfs_work_mirror(fixture_repo)
    before = gitutil.snapshot_refs(work)
    gitutil.run_git(work, "lfs", "migrate", "import", "--everything",
                    "--include=*.gz")
    after = gitutil.snapshot_refs(work)

    mapping = commit_map.graph_map(work, before, after)

    n_commits = len(gitutil.git_out(
        work, "rev-list", *before.values()).splitlines())
    assert len(mapping) == n_commits
    assert mapping[before["refs/heads/main"]] == after["refs/heads/main"]
    # every pair preserves the commit message (metadata-preserving rewrite)
    for old, new in mapping.items():
        old_msg = gitutil.git_out(work, "log", "-1", "--format=%s", old)
        new_msg = gitutil.git_out(work, "log", "-1", "--format=%s", new)
        assert old_msg == new_msg


def test_compose() -> None:
    m1 = {"a": "b", "x": commit_map.ZERO_SHA, "k": "k2"}
    m2 = {"b": "c"}  # no entry for k2 -> identity
    assert commit_map.compose([m1, m2]) == {
        "a": "c", "x": commit_map.ZERO_SHA, "k": "k2"}
    assert commit_map.compose([]) == {}


def test_write_map(tmp_path: Path) -> None:
    out = tmp_path / "commit-map"
    commit_map.write_map({"bbb": "yyy", "aaa": "xxx"}, out)
    assert out.read_text() == "aaa xxx\nbbb yyy\n"
