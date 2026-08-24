from __future__ import annotations

import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Iterator, Optional, Sequence, Set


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


def _symlink_shas_in_tree(payload: bytes, rawlen: int) -> Iterator[str]:
    """Blob shas of the mode-120000 entries of a raw tree object.

    Tree format: repeated `<mode> <name>\0<raw sha>`, mode in ASCII octal.
    """
    i = 0
    while i < len(payload):
        sep = payload.index(b"\0", i)
        mode = payload[i : payload.index(b" ", i)]
        sha = payload[sep + 1 : sep + 1 + rawlen]
        if mode == b"120000":
            yield sha.hex()
        i = sep + 1 + rawlen


def symlink_blob_shas(repo: Path) -> Set[str]:
    """Shas of every blob that any reachable tree uses as a SYMLINK.

    A symlink blob holds its target path, not file content, so rewriting one
    (into an LFS pointer, say) mangles the link. git-lfs skips mode-120000
    entries; anything that pointer-ises blobs behind its back must too.

    Neither `rev-list --objects` nor `cat-file --batch-check` reports modes,
    so the trees themselves are read and parsed. Blobs are never read.
    """
    rev = subprocess.Popen(
        ["git", "-C", str(repo), "rev-list", "--objects", "--all"], stdout=subprocess.PIPE
    )
    check = subprocess.Popen(
        [
            "git",
            "-C",
            str(repo),
            "cat-file",
            "--batch-check=%(objecttype) %(objectname) %(rest)",
        ],
        stdin=rev.stdout,
        stdout=subprocess.PIPE,
    )
    cat = subprocess.Popen(
        ["git", "-C", str(repo), "cat-file", "--batch"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
    )
    assert rev.stdout is not None and check.stdout is not None
    assert cat.stdin is not None and cat.stdout is not None
    rev.stdout.close()  # let rev receive SIGPIPE if check dies
    shas: Set[str] = set()
    try:
        for line in check.stdout:
            parts = line.rstrip(b"\n").split(b" ")
            if len(parts) < 2 or parts[0] != b"tree":
                continue
            # one request, one response: cat's output is drained every
            # iteration, so writing to it cannot deadlock on a full pipe
            cat.stdin.write(parts[1] + b"\n")
            cat.stdin.flush()
            header = cat.stdout.readline().split()
            if len(header) < 3 or header[1] != b"tree":
                continue
            size = int(header[2])
            payload = cat.stdout.read(size + 1)  # object plus its trailing LF
            shas.update(_symlink_shas_in_tree(payload[:size], len(header[0]) // 2))
    finally:
        cat.stdin.close()
        check.stdout.close()
        cat.stdout.close()
        rev.wait()
        check.wait()
        cat.wait()
    return shas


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


def read_blobs_batch(repo: Path, shas: Sequence[str]) -> Dict[str, bytes]:
    """Read many blobs in a single 'git cat-file --batch' call.

    Returns {sha: content} for existing blobs; missing objects are omitted,
    non-blob objects are skipped. Content is parsed by byte offsets, so
    binary payloads (including newlines) are handled correctly."""
    if not shas:
        return {}
    proc = subprocess.run(
        ["git", "-C", str(repo), "cat-file", "--batch"],
        input=("\n".join(shas) + "\n").encode(),
        capture_output=True,
    )
    out = proc.stdout
    result: Dict[str, bytes] = {}
    pos = 0
    while pos < len(out):
        newline = out.find(b"\n", pos)
        if newline < 0:
            break
        header = out[pos:newline].decode(errors="replace").split()
        pos = newline + 1
        if len(header) == 3:  # "<sha> <type> <size>"
            size = int(header[2])
            if header[1] == "blob":
                result[header[0]] = out[pos : pos + size]
            pos += size + 1  # payload + trailing newline
        # 2-token headers ("<sha> missing") carry no payload
    return result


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
