"""Blob transforms for history rewriting, plus a `python -m` worker that runs
git-filter-repo as a library with these transforms as callbacks.

The worker runs in its OWN process because git-filter-repo keeps process-global
state and calls sys.exit/os.chdir; isolating it keeps the caller (and pytest)
clean."""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import List, Optional, Sequence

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


def build_args(job: dict) -> List[str]:
    args = ["--force", "--replace-refs", "delete-no-add"]
    for path in job["purge_paths"]:
        args += ["--path", path]
    for glob in job["purge_globs"]:
        args += ["--path-glob", glob]
    if job["purge_paths"] or job["purge_globs"]:
        args += ["--invert-paths"]
    if job["strip_blobs_bigger_than"]:
        args += ["--strip-blobs-bigger-than", str(job["strip_blobs_bigger_than"])]
    return args


def run_filter(repo: Path, *,
               purge_paths: Sequence[str] = (),
               purge_globs: Sequence[str] = (),
               strip_blobs_bigger_than: Optional[int] = None,
               strip_notebooks: bool = False,
               notebook_extra_keys: Sequence[str] = (),
               raw_ids: Sequence[str] = (),
               lfs_objdir: Optional[Path] = None) -> dict:
    """Run git-filter-repo (as a library, in a worker process) on repo."""
    from . import gitutil

    with tempfile.TemporaryDirectory() as tmp:
        stats_out = Path(tmp) / "stats.json"
        job = {
            "repo": str(Path(repo).resolve()),
            "purge_paths": list(purge_paths),
            "purge_globs": list(purge_globs),
            "strip_blobs_bigger_than": strip_blobs_bigger_than,
            "strip_notebooks": strip_notebooks,
            "notebook_extra_keys": list(notebook_extra_keys),
            "raw_ids": list(raw_ids),
            "lfs_objdir": str(lfs_objdir) if lfs_objdir else None,
            "stats_out": str(stats_out),
        }
        job_file = Path(tmp) / "job.json"
        job_file.write_text(json.dumps(job))
        proc = subprocess.run(
            [sys.executable, "-m", "git_refit.filter_worker", str(job_file)],
            capture_output=True)
        if proc.returncode != 0:
            raise gitutil.GitError(
                "filter worker failed:\n" +
                proc.stderr.decode(errors="replace"))
        return json.loads(stats_out.read_text())


def main(argv: Sequence[str]) -> None:
    job = json.loads(Path(argv[0]).read_text())
    os.chdir(job["repo"])
    import git_filter_repo as fr

    stats = {"notebooks_seen": 0, "notebooks_stripped": 0,
             "notebook_bytes_removed": 0, "pointers_written": 0}
    extra_keys = job["notebook_extra_keys"]
    raw_ids = set(job["raw_ids"])
    objdir = Path(job["lfs_objdir"]) if job["lfs_objdir"] else None

    def blob_callback(blob, metadata) -> None:
        # identify by the blob's ORIGINAL git sha, before any transform
        original_sha = git_blob_sha1(blob.data) if raw_ids else None
        if job["strip_notebooks"] and looks_like_notebook(blob.data):
            stats["notebooks_seen"] += 1
            stripped = strip_notebook_bytes(blob.data, extra_keys)
            if stripped is not None and stripped != blob.data:
                stats["notebooks_stripped"] += 1
                stats["notebook_bytes_removed"] += len(blob.data) - len(stripped)
                blob.data = stripped
        if raw_ids and original_sha in raw_ids:
            blob.data = lfs_pointer_for(blob.data, objdir)
            stats["pointers_written"] += 1

    fr_args = fr.FilteringOptions.parse_args(build_args(job),
                                             error_on_empty=False)
    fr.RepoFilter(fr_args, blob_callback=blob_callback).run()
    Path(job["stats_out"]).write_text(json.dumps(stats))


if __name__ == "__main__":
    main(sys.argv[1:])
