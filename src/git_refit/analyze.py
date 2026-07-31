from __future__ import annotations

import heapq
from pathlib import Path
from typing import List, Sequence, Tuple

from . import gitutil
from .gitutil import BlobRecord

# An LFS pointer file is ~130 bytes; anything bigger cannot be one.
_LFS_POINTER_MAX = 300


def largest_blobs(repo: Path, top: int = 30) -> List[BlobRecord]:
    return heapq.nlargest(top, gitutil.iter_blobs(repo), key=lambda b: b.size)


def tip_lfs_payload(repo: Path, ref: str) -> Tuple[int, int]:
    """(object_count, total_bytes) of LFS content referenced at the tip of ref.

    Counts unique LFS objects (identical files at several paths download
    once), which is what a fresh clone actually transfers."""
    out = gitutil.git_out(repo, "ls-tree", "-r", ref, "--format=%(objectname) %(objectsize)")
    candidates = []
    for line in out.splitlines():
        sha, size = line.split()
        if size != "-" and int(size) < _LFS_POINTER_MAX:  # "-" = submodule entry
            candidates.append(sha)
    count = total = 0
    for data in gitutil.read_blobs_batch(repo, candidates).values():
        if not gitutil.is_lfs_pointer(data[:64]):
            continue
        for pointer_line in data.split(b"\n"):
            if pointer_line.startswith(b"size "):
                count += 1
                total += int(pointer_line.split()[1])
                break
    return count, total


def clone_cost(repo: Path, branches: Sequence[str] = ()) -> dict:
    """What a fresh clone + checkout downloads, per branch: the git pack
    (full history) plus the LFS payload referenced at that branch's tip.

    With no branches given, reports the repo's default branch (HEAD).
    Unknown branches map to None."""
    refs = list(branches)
    if not refs:
        head = gitutil.git_out(repo, "symbolic-ref", "--short", "HEAD", check=False)
        refs = [head or "HEAD"]
    pack_bytes = gitutil.object_stats(repo).get("size-pack", 0) * 1024
    result: dict = {"pack_bytes": pack_bytes, "branches": {}}
    for ref in refs:
        exists = gitutil.run_git(repo, "rev-parse", "--verify", "--quiet", ref, check=False)
        if exists.returncode != 0:
            result["branches"][ref] = None
            continue
        count, lfs_bytes = tip_lfs_payload(repo, ref)
        result["branches"][ref] = {
            "lfs_files": count,
            "lfs_bytes": lfs_bytes,
            "clone_bytes": pack_bytes + lfs_bytes,
        }
    return result


def human_size(n: int) -> str:
    if n < 1024:
        return f"{n}B"
    value = float(n)
    for unit in ("KiB", "MiB", "GiB", "TiB"):
        value /= 1024
        if value < 1024 or unit == "TiB":
            return f"{value:.1f}{unit}"
    raise AssertionError("unreachable")
