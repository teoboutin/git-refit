from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Sequence

from .. import commit_map, filter_worker, gitutil, verify


@dataclass
class LfsResult:
    tracked_versions: int = 0
    stragglers_converted: int = 0
    maps: List[Dict[str, str]] = field(default_factory=list)


def migrate_lfs(repo: Path, patterns: Sequence[str]) -> LfsResult:
    if not patterns:
        return LfsResult()
    result = LfsResult()
    include = ",".join(patterns)

    # pass 1: pattern pass
    before = gitutil.snapshot_refs(repo)
    gitutil.run_git(repo, "lfs", "migrate", "import", "--everything",
                    f"--include={include}")
    after = gitutil.snapshot_refs(repo)
    result.maps.append(commit_map.graph_map(repo, before, after))

    # pass 2: fixup — files .gitattributes already marks as LFS but that were
    # committed raw (contributor without git-lfs, or pre-.gitattributes
    # history). Exclusive with --include, hence a separate invocation.
    before = after
    gitutil.run_git(repo, "lfs", "migrate", "import", "--everything", "--fixup")
    after = gitutil.snapshot_refs(repo)
    result.maps.append(commit_map.graph_map(repo, before, after))

    # pass 3: sweep — git-lfs occasionally leaves matching blobs raw even
    # though it added the .gitattributes rule for them. Convert stragglers
    # directly: store the LFS object, replace the blob with a pointer.
    raw = verify.find_raw_lfs_blobs(repo, patterns)
    if raw.findings:
        objdir = Path(gitutil.git_out(
            repo, "rev-parse", "--absolute-git-dir")) / "lfs" / "objects"
        stats = filter_worker.run_filter(
            repo, raw_ids=sorted({f.sha for f in raw.findings}),
            lfs_objdir=objdir)
        result.stragglers_converted = stats["pointers_written"]
        result.maps.append(commit_map.parse_filter_repo_map(
            commit_map.filter_repo_map_path(repo)))

    out = gitutil.git_out(repo, "lfs", "ls-files", "--all")
    result.tracked_versions = len(out.splitlines()) if out else 0
    return result
