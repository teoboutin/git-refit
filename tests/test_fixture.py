from __future__ import annotations

from git_refit import gitutil

from .fixture_repo import FixtureManifest


def test_fixture_refs(fixture_repo: FixtureManifest) -> None:
    m = fixture_repo
    refs = gitutil.git_out(m.mirror, "for-each-ref", "--format=%(refname)").splitlines()
    assert m.tlpr_ref in refs
    assert "refs/heads/main" in refs
    assert "refs/tags/v1.0" in refs
    assert any(r.startswith("refs/replace/") for r in refs)


def test_fixture_blobs_are_raw(fixture_repo: FixtureManifest) -> None:
    m = fixture_repo
    blobs = {b.path: b for b in gitutil.iter_blobs(m.mirror)}
    for path in (*m.raw_gz_paths, m.tlpr_gz_path):
        assert path in blobs
        assert not gitutil.is_lfs_pointer(gitutil.read_blob_prefix(m.mirror, blobs[path].sha, 64))
    assert blobs[m.big_path].size == 100_000
    assert m.purged_path in blobs and m.purged_glob_victim in blobs


def test_fixture_notebook_has_outputs(fixture_repo: FixtureManifest) -> None:
    m = fixture_repo
    nb_blobs = [b for b in gitutil.iter_blobs(m.mirror) if b.path == m.notebook_path]
    assert nb_blobs  # at least one version reachable
    assert b'"output_type"' in gitutil.read_blob(m.mirror, nb_blobs[0].sha)


def test_fixture_symlink_matches_an_lfs_pattern(fixture_repo: FixtureManifest) -> None:
    m = fixture_repo
    mode, _, sha = gitutil.git_out(m.mirror, "ls-tree", "main", "--", m.symlink_path).split()[:3]
    assert mode == "120000"
    assert gitutil.read_blob(m.mirror, sha) == m.symlink_target.encode()
