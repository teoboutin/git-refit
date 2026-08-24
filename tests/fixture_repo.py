"""Builds a small repo exhibiting every pathology git-refit handles:

- binary files committed RAW despite a .gitattributes LFS rule (via plumbing,
  so a globally-installed git-lfs can never clean-filter them)
- a Jupyter notebook with outputs, in two historical versions
- files to purge by exact path, by glob (case-sensitive), and by size
- a case trap: img/photo.PNG while the config tracks only *.png
- a symlink whose path matches an LFS pattern (data/mesh_link.gz), the shape
  TRUST/TrioCFD use for mesh files: content is the target path, not file data
- a merge commit and an annotated tag (graph + peeling coverage)
- refs/tlpr/1/head holding a blob reachable from nowhere else
- a refs/replace graft on the root commit
"""

from __future__ import annotations

import json
import os
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Optional, Tuple

_ENV = dict(
    os.environ,
    GIT_AUTHOR_NAME="Fixture",
    GIT_AUTHOR_EMAIL="fixture@example.org",
    GIT_COMMITTER_NAME="Fixture",
    GIT_COMMITTER_EMAIL="fixture@example.org",
    GIT_AUTHOR_DATE="2020-01-01T00:00:00 +0000",
    GIT_COMMITTER_DATE="2020-01-01T00:00:00 +0000",
)

NOTEBOOK_WITH_OUTPUTS = json.dumps(
    {
        "cells": [
            {
                "cell_type": "code",
                "execution_count": 3,
                "metadata": {},
                "outputs": [{"output_type": "stream", "name": "stdout", "text": ["hello\n"]}],
                "source": ["print('hello')"],
            }
        ],
        "metadata": {
            "kernelspec": {"name": "python3", "display_name": "Python 3", "language": "python"},
            "language_info": {"name": "python", "version": "3.11.0"},
        },
        "nbformat": 4,
        "nbformat_minor": 5,
    },
    indent=1,
).encode()


def _git(repo: Path, *args: str, input: Optional[bytes] = None) -> str:
    proc = subprocess.run(
        ["git", "-C", str(repo), *args], env=_ENV, input=input, capture_output=True, check=True
    )
    return proc.stdout.decode().strip()


def _commit_raw(repo: Path, files: Dict[str, bytes], message: str) -> str:
    """Commit binary files bypassing ALL filters (hash-object --no-filters)."""
    for rel, data in files.items():
        path = repo / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        sha = _git(repo, "hash-object", "-w", "--no-filters", "--", rel)
        _git(repo, "update-index", "--add", "--cacheinfo", f"100644,{sha},{rel}")
    _git(repo, "commit", "-m", message)
    return _git(repo, "rev-parse", "HEAD")


def _commit_text(repo: Path, files: Dict[str, str], message: str) -> str:
    for rel, text in files.items():
        path = repo / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        _git(repo, "add", "--", rel)
    _git(repo, "commit", "-m", message)
    return _git(repo, "rev-parse", "HEAD")


def _commit_symlinks(repo: Path, links: Dict[str, str], message: str) -> str:
    """Commit symlinks (mode 120000) through the index, no worktree link needed.

    Their blob content is the target PATH — pointer-ising such a blob mangles
    the link, which is exactly what the LFS sweep must not do."""
    for rel, target in links.items():
        sha = _git(repo, "hash-object", "-w", "--stdin", input=target.encode())
        _git(repo, "update-index", "--add", "--cacheinfo", f"120000,{sha},{rel}")
    _git(repo, "commit", "-m", message)
    return _git(repo, "rev-parse", "HEAD")


@dataclass(frozen=True)
class FixtureManifest:
    workdir: Path
    source: Path
    mirror: Path
    root_commit: str
    raw_gz_paths: Tuple[str, str] = ("data/archive.gz", "data/tracked_raw.gz")
    tlpr_gz_path: str = "extra/tlpr_only.gz"
    notebook_path: str = "analysis.ipynb"
    png_path: str = "img/logo.png"
    case_trap_path: str = "img/photo.PNG"
    symlink_path: str = "data/mesh_link.gz"
    symlink_target: str = "archive.gz"
    purged_path: str = "secrets/huge.log"
    purged_glob_victim: str = "trace.LOG"
    big_path: str = "big.bin"
    tlpr_ref: str = "refs/tlpr/1/head"


def config_dict(m: FixtureManifest) -> dict:
    """The canonical migration config for this fixture."""
    return {
        "source": str(m.mirror),
        "output": "migrated.git",
        "lfs": {"track": ["*.gz", "*.png"]},
        "purge": {
            "paths": [m.purged_path],
            "globs": ["*.LOG"],
            "blobs_bigger_than": "50K",
        },
        "notebooks": {
            "strip_outputs": True,
            "extra_keys": ["metadata.kernelspec", "metadata.language_info.version"],
        },
        "refs": {"prune": ["refs/tlpr"], "prune_nonstandard": True, "archive": True},
        "report": {"clone_cost_branches": ["main"]},
    }


def build_fixture(tmp_path: Path) -> FixtureManifest:
    src = tmp_path / "source"
    src.mkdir()
    _git(src, "init", "-b", "main")

    root = _commit_text(
        src,
        {
            "README.md": "fixture\n",
            ".gitattributes": "*.gz filter=lfs diff=lfs merge=lfs -text\n",
        },
        "initial",
    )

    _commit_raw(
        src,
        {
            "data/archive.gz": b"\x1f\x8b" + b"A" * 2000,
            "data/tracked_raw.gz": b"\x1f\x8b" + b"B" * 2000,
            "img/logo.png": b"\x89PNG\r\n" + b"C" * 1000,
            "img/photo.PNG": b"\x89PNG\r\n" + b"D" * 1000,
            "analysis.ipynb": NOTEBOOK_WITH_OUTPUTS,
            "secrets/huge.log": b"secret " * 300,
            "trace.LOG": b"trace " * 100,
            "big.bin": b"x" * 100_000,
        },
        "binaries and friends",
    )

    # symlink whose path matches an LFS pattern (*.gz)
    _commit_symlinks(src, {"data/mesh_link.gz": "archive.gz"}, "mesh symlink")

    # second notebook version, still with outputs
    _commit_raw(
        src,
        {"analysis.ipynb": NOTEBOOK_WITH_OUTPUTS.replace(b"hello", b"world")},
        "update notebook",
    )

    # merge topology
    # NOTE: branch switches use -f because a global git-lfs install makes the
    # plumbing-committed raw *.gz files look "locally modified" (the clean
    # filter runs during worktree/index comparison). Commits are unaffected.
    _git(src, "checkout", "-b", "feature", "main")
    _commit_text(src, {"feature.txt": "f\n"}, "feature work")
    _git(src, "checkout", "-f", "main")
    _git(src, "merge", "--no-ff", "-m", "merge feature", "feature")
    _git(src, "branch", "-D", "feature")
    _git(src, "tag", "-a", "v1.0", "-m", "release")

    # blob reachable ONLY from refs/tlpr/1/head
    _git(src, "checkout", "-b", "tlpr-work", "main")
    tlpr_tip = _commit_raw(src, {"extra/tlpr_only.gz": b"\x1f\x8b" + b"E" * 500}, "tlpr-only work")
    _git(src, "update-ref", "refs/tlpr/1/head", tlpr_tip)
    _git(src, "checkout", "-f", "main")
    _git(src, "branch", "-D", "tlpr-work")

    # replace/graft ref on the root commit
    tree = _git(src, "rev-parse", "HEAD^{tree}")
    orphan = _git(src, "commit-tree", tree, "-m", "graft target")
    _git(src, "update-ref", f"refs/replace/{root}", orphan)

    mirror = tmp_path / "source-mirror.git"
    _git(src, "clone", "--mirror", str(src), str(mirror))
    return FixtureManifest(workdir=tmp_path, source=src, mirror=mirror, root_commit=root)
