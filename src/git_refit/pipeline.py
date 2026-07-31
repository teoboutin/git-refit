from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, List, Optional

from . import analyze, commit_map, gitutil, verify
from .config import MigrationConfig
from .stages import lfs as lfs_stage
from .stages import refs as refs_stage
from .stages import repack as repack_stage
from .stages import rewrite as rewrite_stage
from .stages.lfs import LfsResult
from .stages.rewrite import RewriteResult
from .verify import VerifyResult


class RefitError(RuntimeError):
    pass


@dataclass
class MigrationReport:
    output: Path
    artifacts: Path
    size_before: dict
    size_after: dict
    pruned_refs: List[str]
    rewrite: RewriteResult
    lfs: LfsResult
    verify_lfs: VerifyResult
    verify_notebooks: Optional[VerifyResult]
    clone_cost: dict

    @property
    def ok(self) -> bool:
        if not self.verify_lfs.ok:
            return False
        return self.verify_notebooks is None or self.verify_notebooks.ok

    def to_json(self) -> dict:
        return {
            "ok": self.ok,
            "output": str(self.output),
            "size_before": self.size_before,
            "size_after": self.size_after,
            "clone_cost": self.clone_cost,
            "pruned_refs": self.pruned_refs,
            "rewrite_ran": self.rewrite.ran,
            "rewrite_stats": self.rewrite.stats,
            "lfs_tracked_versions": self.lfs.tracked_versions,
            "lfs_stragglers_converted": self.lfs.stragglers_converted,
            "raw_lfs_findings": [f.path for f in self.verify_lfs.findings],
            "notebook_findings": (
                [f.path for f in self.verify_notebooks.findings] if self.verify_notebooks else None
            ),
        }


def run_migration(
    cfg: MigrationConfig, workdir: Path, log: Callable[[str], None] = print
) -> MigrationReport:
    output = workdir / cfg.output
    if output.exists():
        raise RefitError(f"'{output}' already exists — remove it or change 'output'.")
    artifacts = workdir / (cfg.output + ".artifacts")
    artifacts.mkdir(exist_ok=True)

    log(f"Cloning mirror of {cfg.source} …")
    gitutil.run_git(None, "clone", "--mirror", cfg.source, str(output))
    size_before = repack_stage.size_report(output)

    log("Pruning unwanted refs …")
    to_prune = refs_stage.matching_refs(output, cfg.refs.prune)
    if cfg.refs.prune_nonstandard:
        to_prune += [r for r in refs_stage.nonstandard_refs(output) if r not in to_prune]
    if to_prune:
        if cfg.refs.archive:
            refs_stage.archive_refs(
                output, to_prune, artifacts / "pruned-refs.bundle", artifacts / "pruned-refs.json"
            )
            log(f"  archived {len(to_prune)} ref(s) to pruned-refs.bundle")
        refs_stage.delete_refs(output, to_prune)

    log("Rewriting history (purges, notebooks, replace-refs) …")
    rewrite_result = rewrite_stage.rewrite_history(output, cfg)
    if not rewrite_result.ran:
        log("  no history-rewrite rules configured — skipped.")

    log("Migrating matching files into Git LFS …")
    lfs_result = lfs_stage.migrate_lfs(output, cfg.lfs.track)
    if lfs_result.stragglers_converted:
        log(f"  force-converted {lfs_result.stragglers_converted} straggler(s)")
    if (output / "hooks" / "pre-push").exists():
        log(
            "  note: git-lfs installed a pre-push hook in the mirror; it "
            "silently re-scans all history on every push (see the final "
            "push instructions)."
        )

    all_maps = [rewrite_result.commit_map] if rewrite_result.ran else []
    all_maps += lfs_result.maps
    if all_maps:
        commit_map.write_map(commit_map.compose(all_maps), artifacts / "commit-map")

    log("Repacking …")
    repack_stage.repack(output)
    size_after = repack_stage.size_report(output)
    cost = analyze.clone_cost(output, cfg.report.clone_cost_branches)

    log("Verifying …")
    verify_lfs = verify.find_raw_lfs_blobs(output, cfg.lfs.track)
    verify_notebooks = (
        verify.find_notebooks_with_outputs(output) if cfg.notebooks.strip_outputs else None
    )

    report = MigrationReport(
        output=output,
        artifacts=artifacts,
        size_before=size_before,
        size_after=size_after,
        pruned_refs=to_prune,
        rewrite=rewrite_result,
        lfs=lfs_result,
        verify_lfs=verify_lfs,
        verify_notebooks=verify_notebooks,
        clone_cost=cost,
    )
    (artifacts / "report.json").write_text(json.dumps(report.to_json(), indent=2) + "\n")
    return report
