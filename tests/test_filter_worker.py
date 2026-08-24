from __future__ import annotations

import hashlib
import subprocess
from pathlib import Path

from git_refit import filter_worker

from .fixture_repo import NOTEBOOK_WITH_OUTPUTS


def test_looks_like_notebook() -> None:
    assert filter_worker.looks_like_notebook(NOTEBOOK_WITH_OUTPUTS)
    assert not filter_worker.looks_like_notebook(b"\x1f\x8bnot a notebook")
    # a symlink blob is its target PATH; notebook detection must stay
    # content-based, or symlinks named *.ipynb would be rewritten
    assert not filter_worker.looks_like_notebook(b"../notebooks/analysis.ipynb")


def test_strip_notebook_bytes_removes_outputs_and_is_idempotent() -> None:
    keys = ["metadata.kernelspec", "metadata.language_info.version"]
    stripped = filter_worker.strip_notebook_bytes(NOTEBOOK_WITH_OUTPUTS, keys)
    assert stripped is not None
    assert b'"output_type"' not in stripped
    assert b'"kernelspec"' not in stripped
    assert filter_worker.strip_notebook_bytes(stripped, keys) == stripped


def test_strip_notebook_bytes_rejects_non_notebook() -> None:
    assert filter_worker.strip_notebook_bytes(b"garbage", []) is None


def test_git_blob_sha1_matches_git() -> None:
    data = b"some content\n"
    expected = (
        subprocess.run(
            ["git", "hash-object", "--stdin"], input=data, capture_output=True, check=True
        )
        .stdout.decode()
        .strip()
    )
    assert filter_worker.git_blob_sha1(data) == expected


def test_lfs_pointer_for(tmp_path: Path) -> None:
    data = b"\x1f\x8b" + b"Z" * 100
    pointer = filter_worker.lfs_pointer_for(data, tmp_path)
    sha = hashlib.sha256(data).hexdigest()
    assert (
        pointer
        == (
            f"version https://git-lfs.github.com/spec/v1\noid sha256:{sha}\nsize {len(data)}\n"
        ).encode()
    )
    assert (tmp_path / sha[:2] / sha[2:4] / sha).read_bytes() == data
    # idempotent: writing again is harmless
    assert filter_worker.lfs_pointer_for(data, tmp_path) == pointer
