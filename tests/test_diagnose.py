from __future__ import annotations

from click.testing import CliRunner

from git_refit import diagnose, gitutil, verify
from git_refit.cli import main

from .fixture_repo import FixtureManifest


def _blob_sha(m: FixtureManifest, path: str) -> str:
    return next(b.sha for b in gitutil.iter_blobs(m.mirror) if b.path == path)


def test_blob_provenance(fixture_repo: FixtureManifest) -> None:
    m = fixture_repo
    sha = _blob_sha(m, m.raw_gz_paths[0])
    prov = diagnose.blob_provenance(m.mirror, sha[:10])
    assert prov.sha == sha
    assert prov.objtype == "blob"
    assert not prov.is_pointer
    assert not prov.is_symlink
    assert prov.path == m.raw_gz_paths[0]
    assert prov.commit is not None
    assert "refs/heads/main" in prov.reaching_refs
    assert ".gitattributes" in prov.gitattributes_files
    if prov.attrs is not None:  # git >= 2.40
        assert "lfs" in prov.attrs


def test_blob_provenance_tlpr_only(fixture_repo: FixtureManifest) -> None:
    m = fixture_repo
    prov = diagnose.blob_provenance(m.mirror, _blob_sha(m, m.tlpr_gz_path))
    assert prov.reaching_refs == [m.tlpr_ref]  # the "why was this skipped" answer


def test_diagnose_cli(fixture_repo: FixtureManifest) -> None:
    m = fixture_repo
    sha = _blob_sha(m, m.raw_gz_paths[0])
    result = CliRunner().invoke(main, ["diagnose", str(m.mirror), sha[:10]])
    assert result.exit_code == 0
    assert m.raw_gz_paths[0] in result.output
    assert "RAW" in result.output


def test_force_convert_cli(fixture_repo: FixtureManifest) -> None:
    m = fixture_repo
    work = m.workdir / "fc.git"
    gitutil.run_git(None, "clone", "--mirror", str(m.mirror), str(work))
    result = CliRunner().invoke(main, ["force-convert", str(work), "--track", "*.gz", "--yes"])
    assert result.exit_code == 0, result.output
    assert verify.find_raw_lfs_blobs(work, ["*.gz"]).ok


def test_blob_provenance_flags_symlinks(fixture_repo: FixtureManifest) -> None:
    """'Why is this .gz still raw?' — because it is a symlink."""
    m = fixture_repo
    prov = diagnose.blob_provenance(m.mirror, _blob_sha(m, m.symlink_path))
    assert prov.is_symlink
    assert prov.path == m.symlink_path
    assert not prov.is_pointer


def test_diagnose_cli_names_symlinks(fixture_repo: FixtureManifest) -> None:
    m = fixture_repo
    result = CliRunner().invoke(main, ["diagnose", str(m.mirror), _blob_sha(m, m.symlink_path)])
    assert result.exit_code == 0
    assert "symlink" in result.output
