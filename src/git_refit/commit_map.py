from __future__ import annotations

from pathlib import Path
from typing import Dict

from . import gitutil


def filter_repo_map_path(repo: Path) -> Path:
    git_dir = gitutil.git_out(repo, "rev-parse", "--absolute-git-dir")
    return Path(git_dir) / "filter-repo" / "commit-map"


def parse_filter_repo_map(path: Path) -> Dict[str, str]:
    """git-filter-repo's commit-map: one 'old new' pair per line, complete
    over every rewritten commit ('new' is all zeros for dropped commits)."""
    mapping: Dict[str, str] = {}
    for line in path.read_text().splitlines():
        if not line or line.startswith("old"):  # header line "old ... new"
            continue
        old, new = line.split()
        mapping[old] = new
    return mapping
