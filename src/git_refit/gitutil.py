from __future__ import annotations

import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Iterator, Optional


class GitError(RuntimeError):
    pass


def run_git(
    repo: Optional[Path], *args: str, check: bool = True, input: Optional[bytes] = None
) -> subprocess.CompletedProcess:
    cmd = ["git"] + (["-C", str(repo)] if repo is not None else []) + list(args)
    proc = subprocess.run(cmd, input=input, capture_output=True)
    if check and proc.returncode != 0:
        stderr = proc.stderr.decode(errors="replace").strip()
        raise GitError(f"{' '.join(cmd)} failed ({proc.returncode}): {stderr}")
    return proc


def git_out(repo: Optional[Path], *args: str, check: bool = True) -> str:
    return run_git(repo, *args, check=check).stdout.decode(errors="replace").rstrip("\n")


@dataclass(frozen=True)
class BlobRecord:
    sha: str
    size: int
    path: str


def iter_blobs(repo: Path) -> Iterator[BlobRecord]:
    """Every blob reachable from any ref, streamed.

    In-process equivalent of
    `git rev-list --objects --all | git cat-file --batch-check`.
    git lists each object once, so a blob reachable under several paths
    reports only the first path seen.
    """
    rev = subprocess.Popen(
        ["git", "-C", str(repo), "rev-list", "--objects", "--all"], stdout=subprocess.PIPE
    )
    cat = subprocess.Popen(
        [
            "git",
            "-C",
            str(repo),
            "cat-file",
            "--batch-check=%(objecttype) %(objectname) %(objectsize) %(rest)",
        ],
        stdin=rev.stdout,
        stdout=subprocess.PIPE,
    )
    assert rev.stdout is not None and cat.stdout is not None
    rev.stdout.close()  # let rev receive SIGPIPE if cat dies
    try:
        for line in cat.stdout:
            parts = line.rstrip(b"\n").split(b" ", 3)
            if len(parts) < 4 or parts[0] != b"blob":
                continue
            yield BlobRecord(parts[1].decode(), int(parts[2]), parts[3].decode(errors="replace"))
    finally:
        cat.stdout.close()
        rev.wait()
        cat.wait()


def read_blob_prefix(repo: Path, sha: str, n: int = 256) -> bytes:
    proc = subprocess.Popen(
        ["git", "-C", str(repo), "cat-file", "blob", sha],
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
    )
    assert proc.stdout is not None
    try:
        return proc.stdout.read(n)
    finally:
        proc.stdout.close()
        proc.wait()  # git may die from the early close; that's fine here


def read_blob(repo: Path, sha: str) -> bytes:
    return run_git(repo, "cat-file", "blob", sha).stdout


LFS_POINTER_PREFIX = b"version https://git-lfs"


def is_lfs_pointer(prefix: bytes) -> bool:
    return prefix.startswith(LFS_POINTER_PREFIX)


def snapshot_refs(repo: Path) -> Dict[str, str]:
    """refname -> peeled commit sha, for refs/heads and refs/tags."""
    out = git_out(
        repo,
        "for-each-ref",
        "--format=%(refname) %(objectname) %(*objectname)",
        "refs/heads",
        "refs/tags",
    )
    snap: Dict[str, str] = {}
    for line in out.splitlines():
        fields = line.split(" ")
        name, sha = fields[0], fields[1]
        peeled = fields[2] if len(fields) > 2 and fields[2] else ""
        snap[name] = peeled or sha
    return snap


def object_stats(repo: Path) -> Dict[str, int]:
    stats: Dict[str, int] = {}
    for line in git_out(repo, "count-objects", "-v").splitlines():
        key, _, value = line.partition(": ")
        stats[key] = int(value)
    return stats
