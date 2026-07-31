from __future__ import annotations

from pathlib import Path

from git_refit import commit_map, config, gitutil, verify
from git_refit.stages import rewrite
from .fixture_repo import FixtureManifest, config_dict


def _work_mirror(m: FixtureManifest) -> Path:
    work = m.workdir / "work.git"
    gitutil.run_git(None, "clone", "--mirror", str(m.mirror), str(work))
    return work


def _cfg(m: FixtureManifest) -> config.MigrationConfig:
    return config.MigrationConfig.model_validate(config_dict(m))


def test_needs_rewrite(fixture_repo: FixtureManifest) -> None:
    work = _work_mirror(fixture_repo)
    cfg = _cfg(fixture_repo)
    assert rewrite.needs_rewrite(work, cfg)
    bare = config.MigrationConfig(source="s", output="o")
    # replace refs alone force a rewrite (they must be baked into history)
    assert rewrite.needs_rewrite(work, bare)


def test_rewrite_history(fixture_repo: FixtureManifest) -> None:
    m = fixture_repo
    work = _work_mirror(m)
    old_head = gitutil.git_out(work, "rev-parse", "refs/heads/main")

    result = rewrite.rewrite_history(work, _cfg(m))

    assert result.ran
    paths = {b.path for b in gitutil.iter_blobs(work)}
    assert m.purged_path not in paths          # purged by exact path
    assert m.purged_glob_victim not in paths   # purged by glob (*.LOG)
    assert m.big_path not in paths             # purged by size (50K)
    assert m.raw_gz_paths[0] in paths          # NOT purged: LFS comes later
    assert verify.find_notebooks_with_outputs(work).ok
    assert result.stats["notebooks_seen"] >= 2
    assert result.stats["notebooks_stripped"] >= 2
    assert result.stats["notebook_bytes_removed"] > 0

    # replace refs baked in and removed
    refs = gitutil.git_out(work, "for-each-ref", "--format=%(refname)")
    assert "refs/replace/" not in refs

    # complete commit-map: old head has a (changed) image
    assert old_head in result.commit_map
    assert result.commit_map[old_head] != old_head
    new_head = gitutil.git_out(work, "rev-parse", "refs/heads/main")
    assert result.commit_map[old_head] == new_head


def test_rewrite_skipped_when_nothing_to_do(fixture_repo: FixtureManifest) -> None:
    m = fixture_repo
    work = _work_mirror(m)
    # remove the replace ref so nothing forces a rewrite
    replace = gitutil.git_out(work, "for-each-ref", "--format=%(refname)",
                              "refs/replace").splitlines()
    for ref in replace:
        gitutil.run_git(work, "update-ref", "-d", ref)
    cfg = config.MigrationConfig(source="s", output="o")
    result = rewrite.rewrite_history(work, cfg)
    assert not result.ran and result.commit_map == {}
