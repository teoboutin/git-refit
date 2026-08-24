from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

from git_refit import gitutil

ENV = dict(
    os.environ,
    GIT_AUTHOR_NAME="T",
    GIT_AUTHOR_EMAIL="t@t",
    GIT_COMMITTER_NAME="T",
    GIT_COMMITTER_EMAIL="t@t",
)


def make_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "r"
    repo.mkdir()

    def g(*args: str) -> None:
        subprocess.run(
            ["git", "-C", str(repo), *args],
            check=True,
            env=ENV,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )

    g("init", "-b", "main")
    (repo / "a.txt").write_text("hello\n")
    (repo / "b.bin").write_bytes(b"\x00" * 500)
    g("add", ".")
    g("commit", "-m", "one")
    g("tag", "-a", "v1", "-m", "v1")
    return repo


def test_git_out_and_error(tmp_path: Path) -> None:
    repo = make_repo(tmp_path)
    assert gitutil.git_out(repo, "rev-parse", "--abbrev-ref", "HEAD") == "main"
    with pytest.raises(gitutil.GitError):
        gitutil.run_git(repo, "rev-parse", "--verify", "no-such-ref")


def test_iter_blobs(tmp_path: Path) -> None:
    repo = make_repo(tmp_path)
    blobs = {b.path: b for b in gitutil.iter_blobs(repo)}
    assert set(blobs) == {"a.txt", "b.bin"}
    assert blobs["b.bin"].size == 500
    assert len(blobs["a.txt"].sha) == 40


def test_read_blob_and_pointer_detection(tmp_path: Path) -> None:
    repo = make_repo(tmp_path)
    sha = next(b.sha for b in gitutil.iter_blobs(repo) if b.path == "a.txt")
    assert gitutil.read_blob(repo, sha) == b"hello\n"
    assert gitutil.read_blob_prefix(repo, sha, 3) == b"hel"
    assert not gitutil.is_lfs_pointer(b"hello\n")
    assert gitutil.is_lfs_pointer(
        b"version https://git-lfs.github.com/spec/v1\noid sha256:aa\nsize 1\n"
    )


def test_snapshot_refs_peels_tags(tmp_path: Path) -> None:
    repo = make_repo(tmp_path)
    snap = gitutil.snapshot_refs(repo)
    head = gitutil.git_out(repo, "rev-parse", "HEAD")
    assert snap["refs/heads/main"] == head
    assert snap["refs/tags/v1"] == head  # annotated tag peeled to the commit


def test_object_stats(tmp_path: Path) -> None:
    repo = make_repo(tmp_path)
    stats = gitutil.object_stats(repo)
    assert stats["count"] >= 4  # 2 blobs + tree(s) + commit + tag


def test_read_blobs_batch(tmp_path: Path) -> None:
    repo = make_repo(tmp_path)
    blobs = {b.path: b.sha for b in gitutil.iter_blobs(repo)}
    data = gitutil.read_blobs_batch(repo, [blobs["a.txt"], blobs["b.bin"], "0" * 40])
    assert data[blobs["a.txt"]] == b"hello\n"
    assert data[blobs["b.bin"]] == b"\x00" * 500  # binary content survives parsing
    assert "0" * 40 not in data  # missing objects are omitted
    assert gitutil.read_blobs_batch(repo, []) == {}


def test_symlink_blob_shas(tmp_path: Path) -> None:
    repo = make_repo(tmp_path)
    link_sha = (
        subprocess.run(
            ["git", "-C", str(repo), "hash-object", "-w", "--stdin"],
            input=b"a.txt",
            check=True,
            capture_output=True,
        )
        .stdout.decode()
        .strip()
    )
    for args in (
        ("update-index", "--add", "--cacheinfo", f"120000,{link_sha},link.txt"),
        ("commit", "-m", "link"),
    ):
        subprocess.run(
            ["git", "-C", str(repo), *args], check=True, env=ENV, stdout=subprocess.DEVNULL
        )

    shas = gitutil.symlink_blob_shas(repo)

    assert shas == {link_sha}
    regular = {b.sha for b in gitutil.iter_blobs(repo) if b.path in ("a.txt", "b.bin")}
    assert not (shas & regular)  # regular files are never reported
