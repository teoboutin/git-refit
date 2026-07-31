from __future__ import annotations

from dataclasses import dataclass, field
from fnmatch import fnmatchcase
from pathlib import Path
from typing import List, Sequence

from . import gitutil


@dataclass(frozen=True)
class Finding:
    sha: str
    path: str
    detail: str


@dataclass
class VerifyResult:
    checked: int = 0
    findings: List[Finding] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.findings


def matches_any(path: str, patterns: Sequence[str]) -> bool:
    """Case-sensitive glob match on the full path; '*' crosses '/'."""
    return any(fnmatchcase(path, pat) for pat in patterns)


def find_raw_lfs_blobs(repo: Path, patterns: Sequence[str]) -> VerifyResult:
    """Blobs whose path matches an LFS pattern but whose content is raw
    (i.e. not a Git LFS pointer). Scans ALL reachable history."""
    result = VerifyResult()
    if not patterns:
        return result
    for blob in gitutil.iter_blobs(repo):
        if not matches_any(blob.path, patterns):
            continue
        result.checked += 1
        if not gitutil.is_lfs_pointer(gitutil.read_blob_prefix(repo, blob.sha, 64)):
            result.findings.append(
                Finding(blob.sha, blob.path, "raw blob where an LFS pointer is expected")
            )
    return result


def find_notebooks_with_outputs(repo: Path) -> VerifyResult:
    """Notebook blobs anywhere in history that still contain cell outputs."""
    result = VerifyResult()
    for blob in gitutil.iter_blobs(repo):
        if not blob.path.endswith(".ipynb"):
            continue
        result.checked += 1
        if b'"output_type"' in gitutil.read_blob(repo, blob.sha):
            result.findings.append(
                Finding(blob.sha, blob.path, "notebook still contains cell outputs")
            )
    return result
