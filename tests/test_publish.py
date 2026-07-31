from __future__ import annotations

from pathlib import Path

from click.testing import CliRunner

from git_refit import gitutil, publish
from git_refit.cli import main
from git_refit.stages import lfs as lfs_stage

from .fixture_repo import FixtureManifest


def _migrated_mirror(m: FixtureManifest, name: str) -> Path:
    work = m.workdir / name
    gitutil.run_git(None, "clone", "--mirror", str(m.mirror), str(work))
    for ref in gitutil.git_out(
        work, "for-each-ref", "--format=%(refname)", "refs/replace", "refs/tlpr"
    ).splitlines():
        gitutil.run_git(work, "update-ref", "-d", ref)
    lfs_stage.migrate_lfs(work, ["*.gz", "*.png"])
    return work


def _gitlab_double(m: FixtureManifest, name: str) -> Path:
    """A bare repo playing the GitLab role, pre-populated with the OLD
    un-migrated push (stale refs/tlpr and all)."""
    target = m.workdir / name
    gitutil.run_git(None, "clone", "--mirror", str(m.mirror), str(target))
    return target


def _refs(repo: Path, *namespaces: str) -> str:
    return gitutil.git_out(repo, "for-each-ref", "--format=%(objectname) %(refname)", *namespaces)


def test_chunks() -> None:
    assert list(publish._chunks(["a", "b", "c", "d", "e"], 2)) == [["a", "b"], ["c", "d"], ["e"]]
    assert list(publish._chunks([], 3)) == []


def test_publish_to_empty_remote_without_force(fixture_repo: FixtureManifest) -> None:
    m = fixture_repo
    work = _migrated_mirror(m, "pub0.git")
    target = m.workdir / "empty.git"
    gitutil.run_git(None, "init", "--bare", "-q", str(target))
    gitutil.run_git(work, "remote", "add", "gitlab", str(target))

    result = publish.publish(work, "gitlab", batch_size=2, log=lambda s: None)

    assert result.ok and result.failed_refs == [] and result.mismatches == []
    assert _refs(target, "refs/heads", "refs/tags") == _refs(work, "refs/heads", "refs/tags")
    assert sum(1 for f in (target / "lfs" / "objects").rglob("*") if f.is_file()) >= 3


def test_publish_without_force_rejects_existing_history(fixture_repo: FixtureManifest) -> None:
    m = fixture_repo
    work = _migrated_mirror(m, "pub5.git")
    target = _gitlab_double(m, "gitlab5.git")  # already holds the old push
    gitutil.run_git(work, "remote", "add", "gitlab", str(target))

    result = publish.publish(work, "gitlab", batch_size=2, log=lambda s: None)

    assert not result.ok
    # rewritten history is unrelated -> every existing ref is non-fast-forward
    assert "refs/heads/main" in result.failed_refs
    # the old remote refs were left untouched
    old_main = gitutil.git_out(m.mirror, "rev-parse", "refs/heads/main")
    assert gitutil.git_out(target, "rev-parse", "refs/heads/main") == old_main
    assert _refs(target, "refs/tlpr") != ""  # no stale-ref deletion without force


def test_publish_end_to_end(fixture_repo: FixtureManifest) -> None:
    m = fixture_repo
    work = _migrated_mirror(m, "pub.git")
    target = _gitlab_double(m, "gitlab.git")
    gitutil.run_git(work, "remote", "add", "gitlab", str(target))
    # leftover tracking ref, as created by earlier manual push attempts
    head = gitutil.git_out(work, "rev-parse", "refs/heads/main")
    gitutil.run_git(work, "update-ref", "refs/remotes/gitlab/junk", head)

    result = publish.publish(work, "gitlab", batch_size=2, force=True, log=lambda s: None)

    assert result.ok
    assert result.failed_refs == [] and result.mismatches == []
    assert result.branches_pushed >= 1 and result.tags_pushed >= 1
    assert result.lfs_objects >= 3

    # remote heads/tags are exactly the migrated ones
    assert _refs(target, "refs/heads", "refs/tags") == _refs(work, "refs/heads", "refs/tags")
    # stale refs from the old push were deleted by the final --mirror pass
    assert _refs(target, "refs/tlpr", "refs/replace") == ""
    # no tracking refs pushed to the remote, and none left locally
    assert _refs(target, "refs/remotes") == ""
    assert _refs(work, "refs/remotes") == ""
    # LFS objects arrived on the target
    assert sum(1 for f in (target / "lfs" / "objects").rglob("*") if f.is_file()) >= 3


def test_publish_isolates_rejected_refs(fixture_repo: FixtureManifest) -> None:
    m = fixture_repo
    work = _migrated_mirror(m, "pub2.git")
    target = _gitlab_double(m, "gitlab2.git")
    gitutil.run_git(work, "remote", "add", "gitlab", str(target))
    # a branch the server refuses (per-ref 'update' hook, like a push rule)
    gitutil.run_git(work, "branch", "reject-me", "main")
    hook = target / "hooks" / "update"
    hook.write_text('#!/bin/sh\ncase "$1" in */reject-me) exit 1;; esac\nexit 0\n')
    hook.chmod(0o755)

    result = publish.publish(work, "gitlab", batch_size=2, force=True, log=lambda s: None)

    assert not result.ok
    assert result.failed_refs == ["refs/heads/reject-me"]
    # everything else still landed
    main_sha = gitutil.git_out(work, "rev-parse", "refs/heads/main")
    assert gitutil.git_out(target, "rev-parse", "refs/heads/main") == main_sha


def test_publish_cli_confirmation_and_run(fixture_repo: FixtureManifest) -> None:
    m = fixture_repo
    work = _migrated_mirror(m, "pub3.git")
    target = _gitlab_double(m, "gitlab3.git")
    gitutil.run_git(work, "remote", "add", "gitlab", str(target))

    mismatch = CliRunner().invoke(main, ["publish", str(work), "gitlab"], input="wrong\n")
    assert mismatch.exit_code != 0

    result = CliRunner().invoke(main, ["publish", str(work), "gitlab", "--force", "--yes"])
    assert result.exit_code == 0, result.output
    assert "OK" in result.output


def test_publish_unknown_remote(fixture_repo: FixtureManifest) -> None:
    work = _migrated_mirror(fixture_repo, "pub4.git")
    result = CliRunner().invoke(main, ["publish", str(work), "nope", "--yes"])
    assert result.exit_code != 0
    assert "remote" in result.output.lower()
