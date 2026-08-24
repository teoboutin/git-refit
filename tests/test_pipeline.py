from __future__ import annotations

import json

import pytest
from click.testing import CliRunner

from git_refit import config, gitutil, pipeline, verify
from git_refit.cli import main

from .fixture_repo import FixtureManifest, config_dict


def _cfg(m: FixtureManifest) -> config.MigrationConfig:
    return config.MigrationConfig.model_validate(config_dict(m))


def test_end_to_end(fixture_repo: FixtureManifest) -> None:
    m = fixture_repo
    old_head = gitutil.git_out(m.mirror, "rev-parse", "refs/heads/main")

    report = pipeline.run_migration(_cfg(m), m.workdir, log=lambda s: None)

    assert report.ok
    out = m.workdir / "migrated.git"
    art = m.workdir / "migrated.git.artifacts"
    assert out.is_dir() and art.is_dir()

    # verifications green on the result
    assert verify.find_raw_lfs_blobs(out, ["*.gz", "*.png"]).ok
    assert verify.find_notebooks_with_outputs(out).ok

    # purges applied everywhere in history
    paths = {b.path for b in gitutil.iter_blobs(out)}
    assert m.purged_path not in paths
    assert m.purged_glob_victim not in paths
    assert m.big_path not in paths
    assert m.tlpr_gz_path not in paths  # pruned with refs/tlpr
    assert m.case_trap_path in paths  # untracked case-trap survives raw

    # symlinks matching an LFS pattern keep their target, not a pointer
    mode, _, sha = gitutil.git_out(out, "ls-tree", "main", "--", m.symlink_path).split()[:3]
    assert mode == "120000"
    assert gitutil.read_blob(out, sha) == m.symlink_target.encode()

    # pruned refs: gone from the repo, archived in the bundle
    assert m.tlpr_ref not in gitutil.git_out(out, "for-each-ref", "--format=%(refname)")
    bundle_heads = gitutil.git_out(None, "bundle", "list-heads", str(art / "pruned-refs.bundle"))
    assert m.tlpr_ref in bundle_heads

    # commit-map artifact: original head -> final head
    mapping = dict(line.split() for line in (art / "commit-map").read_text().splitlines())
    new_head = gitutil.git_out(out, "rev-parse", "refs/heads/main")
    assert mapping[old_head] == new_head

    # report artifact exists and is JSON with the size delta
    data = json.loads((art / "report.json").read_text())
    assert data["ok"] is True
    assert data["size_before"]["disk_bytes"] > 0

    # clone_cost section: pack + LFS payload at the configured branch tip
    cost = data["clone_cost"]
    assert cost["pack_bytes"] > 0
    main_cost = cost["branches"]["main"]
    assert main_cost["lfs_files"] > 0
    assert main_cost["clone_bytes"] == cost["pack_bytes"] + main_cost["lfs_bytes"]


def test_refuses_existing_output(fixture_repo: FixtureManifest) -> None:
    m = fixture_repo
    (m.workdir / "migrated.git").mkdir()
    with pytest.raises(pipeline.RefitError):
        pipeline.run_migration(_cfg(m), m.workdir, log=lambda s: None)


def test_run_cli_confirmation_mismatch(fixture_repo: FixtureManifest, monkeypatch) -> None:
    m = fixture_repo
    cfg_file = m.workdir / "cfg.jsonc"
    cfg_file.write_text(json.dumps(config_dict(m)))
    monkeypatch.chdir(m.workdir)
    result = CliRunner().invoke(main, ["run", str(cfg_file)], input="wrong\n")
    assert result.exit_code != 0
    assert not (m.workdir / "migrated.git").exists()


def test_run_cli_yes(fixture_repo: FixtureManifest, monkeypatch) -> None:
    m = fixture_repo
    cfg_file = m.workdir / "cfg.jsonc"
    cfg_file.write_text(json.dumps(config_dict(m)))
    monkeypatch.chdir(m.workdir)
    result = CliRunner().invoke(main, ["run", str(cfg_file), "--yes"])
    assert result.exit_code == 0, result.output
    assert "re-clone" in result.output  # next-steps epilog printed
    assert "Clone cost main:" in result.output
    # push sequence: LFS objects first, then refs with the pre-push hook
    # skipped (the hook silently re-scans all history on a --mirror push)
    assert "git lfs push --all" in result.output
    assert "--no-verify" in result.output
    assert "pre-push" in result.output
