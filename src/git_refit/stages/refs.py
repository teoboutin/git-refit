from __future__ import annotations

import json
from pathlib import Path
from typing import Dict, List, Sequence

from .. import gitutil

_STANDARD_PREFIXES = ("refs/heads/", "refs/tags/", "refs/replace/")


def matching_refs(repo: Path, namespaces: Sequence[str]) -> List[str]:
    if not namespaces:
        return []
    out = gitutil.git_out(repo, "for-each-ref", "--format=%(refname)",
                          *namespaces)
    return out.splitlines() if out else []


def nonstandard_refs(repo: Path) -> List[str]:
    """Refs that neither 'git lfs migrate --everything' traverses nor the
    rewrite stage handles (refs/replace is baked into history there)."""
    out = gitutil.git_out(repo, "for-each-ref", "--format=%(refname)")
    return [ref for ref in out.splitlines()
            if not ref.startswith(_STANDARD_PREFIXES)]


def delete_refs(repo: Path, refnames: Sequence[str]) -> None:
    for ref in refnames:
        gitutil.run_git(repo, "update-ref", "-d", ref)


def archive_refs(repo: Path, refnames: Sequence[str],
                 bundle_path: Path, sidecar_path: Path) -> None:
    """Preserve refs about to be pruned: commit-ish refs into a bundle,
    tree/blob refs (bundles can't hold them) into a JSON sidecar."""
    commitish: List[str] = []
    other: Dict[str, Dict[str, str]] = {}
    for ref in refnames:
        sha = gitutil.git_out(repo, "rev-parse", ref)
        peeled = gitutil.run_git(repo, "rev-parse", "--verify", "--quiet",
                                 f"{sha}^{{commit}}", check=False)
        if peeled.returncode == 0:
            commitish.append(ref)
        else:
            objtype = gitutil.git_out(repo, "cat-file", "-t", sha)
            other[ref] = {"sha": sha, "type": objtype}
    if commitish:
        gitutil.run_git(repo, "bundle", "create", str(bundle_path), *commitish)
    sidecar_path.write_text(json.dumps(
        {"bundled": commitish, "not_bundled": other}, indent=2) + "\n")
