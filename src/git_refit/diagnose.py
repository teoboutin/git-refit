from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional

from . import gitutil


@dataclass
class Provenance:
    sha: str
    objtype: str
    is_pointer: bool
    is_symlink: bool
    commit: Optional[str]
    path: Optional[str]
    reaching_refs: List[str]
    attrs: Optional[str]
    gitattributes_files: List[str]


def blob_provenance(repo: Path, sha_prefix: str) -> Provenance:
    """Everything needed to answer 'why did the migration skip this blob?':
    the commit that introduced it, the refs that can reach that commit, and
    the .gitattributes rules in effect for its path at that commit."""
    sha = gitutil.git_out(repo, "rev-parse", "--verify", sha_prefix)
    objtype = gitutil.git_out(repo, "cat-file", "-t", sha)
    is_pointer = gitutil.is_lfs_pointer(gitutil.read_blob_prefix(repo, sha, 64))

    commit: Optional[str] = None
    path: Optional[str] = None
    is_symlink = False
    reaching_refs: List[str] = []
    attrs: Optional[str] = None
    gitattributes_files: List[str] = []

    log_out = gitutil.git_out(
        repo, "log", "--all", "--format=%H", f"--find-object={sha}", check=False
    )
    if log_out:
        # Prefer a commit reachable from a real ref: a refs/replace graft
        # target can also "introduce" the blob but is a misleading answer.
        candidates = log_out.splitlines()
        commit = candidates[0]
        for cand in candidates:
            refs = gitutil.git_out(
                repo, "for-each-ref", "--contains", cand, "--format=%(refname)"
            ).splitlines()
            if any(not r.startswith("refs/replace/") for r in refs):
                commit = cand
                break
        raw = gitutil.git_out(
            repo, "log", "-1", "--format=", "--raw", f"--find-object={sha}", commit
        )
        for line in raw.splitlines():
            if "\t" in line:
                meta, path = line.split("\t", 1)
                # ':<srcmode> <dstmode> <srcsha> <dstsha> <status>' — mode
                # 120000 means the blob is a symlink target, never LFS material
                fields = meta.split()
                is_symlink = len(fields) > 1 and fields[1] == "120000"
                break
        reaching_refs = gitutil.git_out(
            repo, "for-each-ref", "--contains", commit, "--format=%(refname)"
        ).splitlines()
        gitattributes_files = [
            p
            for p in gitutil.git_out(repo, "ls-tree", "-r", "--name-only", commit).splitlines()
            if p.endswith(".gitattributes")
        ]
        if path is not None:
            proc = gitutil.run_git(
                repo,
                "check-attr",
                f"--source={commit}",
                "filter",
                "diff",
                "merge",
                "text",
                "--",
                path,
                check=False,
            )
            if proc.returncode == 0:  # git >= 2.40
                attrs = proc.stdout.decode(errors="replace").strip()
    return Provenance(
        sha=sha,
        objtype=objtype,
        is_pointer=is_pointer,
        is_symlink=is_symlink,
        commit=commit,
        path=path,
        reaching_refs=reaching_refs,
        attrs=attrs,
        gitattributes_files=gitattributes_files,
    )
