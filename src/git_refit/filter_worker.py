"""Blob transforms for history rewriting, plus a `python -m` worker that runs
git-filter-repo as a library with these transforms as callbacks.

The worker runs in its OWN process because git-filter-repo keeps process-global
state and calls sys.exit/os.chdir; isolating it keeps the caller (and pytest)
clean."""
from __future__ import annotations

import hashlib
import subprocess
import sys
from pathlib import Path
from typing import Optional, Sequence

_NB_MARKERS = (b'"nbformat"', b'"cells"')


def looks_like_notebook(data: bytes) -> bool:
    return all(marker in data for marker in _NB_MARKERS)


def _nbstripout_cmd() -> str:
    """nbstripout installed next to this interpreter (works without an
    activated venv), falling back to PATH lookup."""
    colocated = Path(sys.executable).parent / "nbstripout"
    return str(colocated) if colocated.exists() else "nbstripout"


def strip_notebook_bytes(data: bytes,
                         extra_keys: Sequence[str]) -> Optional[bytes]:
    """nbstripout-cleaned bytes, or None if not a notebook / nbstripout failed.

    Pipes through the real nbstripout so cleaned history is byte-identical to
    what a commit-time nbstripout filter with the same extra_keys produces."""
    if not looks_like_notebook(data):
        return None
    cmd = [_nbstripout_cmd()]
    if extra_keys:
        cmd += ["--extra-keys", " ".join(extra_keys)]
    proc = subprocess.run(cmd, input=data, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL)
    if proc.returncode != 0 or not proc.stdout.strip():
        return None
    return proc.stdout


def git_blob_sha1(data: bytes) -> str:
    h = hashlib.sha1()
    h.update(b"blob %d\0" % len(data))
    h.update(data)
    return h.hexdigest()


def lfs_pointer_for(data: bytes, objdir: Path) -> bytes:
    """Store data as a Git LFS object under objdir; return the pointer content."""
    sha = hashlib.sha256(data).hexdigest()
    obj_dir = objdir / sha[:2] / sha[2:4]
    obj_dir.mkdir(parents=True, exist_ok=True)
    obj_path = obj_dir / sha
    if not obj_path.exists():
        obj_path.write_bytes(data)
    return (f"version https://git-lfs.github.com/spec/v1\n"
            f"oid sha256:{sha}\nsize {len(data)}\n").encode()
