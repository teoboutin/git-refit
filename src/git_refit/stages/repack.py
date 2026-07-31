from __future__ import annotations

from pathlib import Path

from .. import gitutil


def repack(repo: Path) -> None:
    gitutil.run_git(repo, "reflog", "expire", "--expire=now", "--all",
                    check=False)
    gitutil.run_git(repo, "gc", "--prune=now")


def size_report(repo: Path) -> dict:
    disk_bytes = sum(f.stat().st_size for f in Path(repo).rglob("*")
                     if f.is_file())
    return {"count_objects": gitutil.object_stats(repo),
            "disk_bytes": disk_bytes}
