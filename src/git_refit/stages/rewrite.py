from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict

from .. import commit_map, filter_worker
from ..config import MigrationConfig
from . import refs as refs_stage


@dataclass
class RewriteResult:
    ran: bool
    stats: dict = field(default_factory=dict)
    commit_map: Dict[str, str] = field(default_factory=dict)


def needs_rewrite(repo: Path, cfg: MigrationConfig) -> bool:
    if (
        cfg.purge.paths
        or cfg.purge.globs
        or cfg.purge.blobs_bigger_than
        or cfg.notebooks.strip_outputs
    ):
        return True
    # replace/graft refs must be baked into history even with no other rules:
    # 'git lfs migrate --everything' ignores refs/replace, so grafted blobs
    # would otherwise stay raw.
    return bool(refs_stage.matching_refs(repo, ["refs/replace"]))


def rewrite_history(repo: Path, cfg: MigrationConfig) -> RewriteResult:
    if not needs_rewrite(repo, cfg):
        return RewriteResult(ran=False)
    stats = filter_worker.run_filter(
        repo,
        purge_paths=cfg.purge.paths,
        purge_globs=cfg.purge.globs,
        strip_blobs_bigger_than=cfg.purge.blobs_bigger_than_bytes,
        strip_notebooks=cfg.notebooks.strip_outputs,
        notebook_extra_keys=cfg.notebooks.extra_keys,
    )
    mapping = commit_map.parse_filter_repo_map(commit_map.filter_repo_map_path(repo))
    return RewriteResult(ran=True, stats=stats, commit_map=mapping)
