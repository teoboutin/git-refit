from __future__ import annotations

from pathlib import Path
from typing import Dict, List, Sequence, Tuple

from . import gitutil

ZERO_SHA = "0" * 40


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


def _parent_table(repo: Path, tips: Sequence[str]) -> Dict[str, List[str]]:
    if not tips:
        return {}
    out = gitutil.run_git(repo, "rev-list", "--parents",
                          *tips).stdout.decode()
    table: Dict[str, List[str]] = {}
    for line in out.splitlines():
        shas = line.split()
        table[shas[0]] = shas[1:]
    return table


def graph_map(repo: Path, old_refs: Dict[str, str],
              new_refs: Dict[str, str]) -> Dict[str, str]:
    """old->new commit map across a topology-preserving rewrite.

    'git lfs migrate' keeps author, committer, message and parent structure,
    changing only trees — so pairing commits positionally while walking both
    graphs from matching ref tips is exact. Both graphs must still be present
    in the repo (i.e. call this before gc)."""
    old_table = _parent_table(repo, list(old_refs.values()))
    new_table = _parent_table(repo, list(new_refs.values()))
    mapping: Dict[str, str] = {}
    queue: List[Tuple[str, str]] = [
        (old_sha, new_refs[name])
        for name, old_sha in old_refs.items() if name in new_refs]
    while queue:
        old, new = queue.pop()
        if old in mapping:
            continue
        mapping[old] = new
        for old_parent, new_parent in zip(old_table.get(old, []),
                                          new_table.get(new, [])):
            queue.append((old_parent, new_parent))
    return mapping


def compose(maps: Sequence[Dict[str, str]]) -> Dict[str, str]:
    """Chain per-pass maps into one original->final map.

    The first map's domain is the original commit set (each rewriting pass
    emits a complete map). Missing entries mean 'unchanged'; ZERO_SHA
    (a commit dropped by filter-repo) is absorbing."""
    if not maps:
        return {}
    result: Dict[str, str] = {}
    for original in maps[0]:
        current = original
        for mapping in maps:
            if current == ZERO_SHA:
                break
            current = mapping.get(current, current)
        result[original] = current
    return result


def write_map(mapping: Dict[str, str], path: Path) -> None:
    lines = [f"{old} {new}\n" for old, new in sorted(mapping.items())]
    path.write_text("".join(lines))
