from __future__ import annotations

import heapq
from pathlib import Path
from typing import List

from . import gitutil
from .gitutil import BlobRecord


def largest_blobs(repo: Path, top: int = 30) -> List[BlobRecord]:
    return heapq.nlargest(top, gitutil.iter_blobs(repo), key=lambda b: b.size)


def human_size(n: int) -> str:
    if n < 1024:
        return f"{n}B"
    value = float(n)
    for unit in ("KiB", "MiB", "GiB", "TiB"):
        value /= 1024
        if value < 1024 or unit == "TiB":
            return f"{value:.1f}{unit}"
    raise AssertionError("unreachable")
