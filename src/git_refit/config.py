from __future__ import annotations

import re
from pathlib import Path
from typing import List, Optional

import json5
from pydantic import BaseModel, ConfigDict, Field, field_validator

_SIZE_RE = re.compile(r"^(\d+)\s*([KMG]?)B?$", re.IGNORECASE)
_UNITS = {"": 1, "K": 1024, "M": 1024**2, "G": 1024**3}


def parse_size(text: str) -> int:
    m = _SIZE_RE.match(text.strip())
    if not m:
        raise ValueError(f"unparseable size {text!r} (expected e.g. '50M', '100K', '1G')")
    return int(m.group(1)) * _UNITS[m.group(2).upper()]


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class LfsConfig(_Model):
    track: List[str] = Field(
        default_factory=list,
        description="Glob patterns of paths to move into Git LFS, e.g. '*.gz'. "
        "CASE-SENSITIVE ('*.png' does not match photo.PNG). "
        "Empty list disables the LFS step.",
    )

    @field_validator("track")
    @classmethod
    def _no_bare_extensions(cls, patterns: List[str]) -> List[str]:
        for pat in patterns:
            if "*" not in pat and "?" not in pat and "/" not in pat:
                raise ValueError(
                    f"suspicious LFS pattern {pat!r}: a bare extension like "
                    f"'.gz' matches nothing — write '*.gz'"
                )
        return patterns


class PurgeConfig(_Model):
    paths: List[str] = Field(
        default_factory=list,
        description="Exact paths (or 'dir/' prefixes) to DELETE from history "
        "entirely. Removed, NOT moved to LFS.",
    )
    globs: List[str] = Field(
        default_factory=list,
        description="Shell-style glob patterns to DELETE from history "
        "entirely ('*' does not cross '/'). Case-sensitive.",
    )
    blobs_bigger_than: Optional[str] = Field(
        None,
        description="Also DELETE any blob larger than this (e.g. '50M'), "
        "blind to file type. null disables.",
    )

    @field_validator("blobs_bigger_than")
    @classmethod
    def _valid_size(cls, value: Optional[str]) -> Optional[str]:
        if value is not None:
            parse_size(value)
        return value

    @property
    def blobs_bigger_than_bytes(self) -> Optional[int]:
        return parse_size(self.blobs_bigger_than) if self.blobs_bigger_than else None


class NotebooksConfig(_Model):
    strip_outputs: bool = Field(
        False,
        description="Strip Jupyter notebook outputs/metadata from ALL history "
        "as if nbstripout had always been applied.",
    )
    extra_keys: List[str] = Field(
        default_factory=list,
        description="Extra metadata keys for nbstripout --extra-keys. MUST "
        "match the commit-time filter so cleaned history is "
        "byte-identical to what the live filter produces.",
    )


class RefsConfig(_Model):
    prune: List[str] = Field(
        default_factory=list,
        description="Ref namespaces to delete before rewriting, e.g. "
        "'refs/tlpr' (Tuleap pull-request refs). Commits reachable "
        "only from these are dropped from the rewrite.",
    )
    prune_nonstandard: bool = Field(
        True,
        description="Delete every ref outside refs/heads and refs/tags "
        "(refs/replace is baked into history instead). "
        "'git lfs migrate --everything' does not traverse such "
        "refs, so keeping them leaves raw blobs behind.",
    )
    archive: bool = Field(
        True,
        description="Before deleting pruned refs, archive them into "
        "pruned-refs.bundle in the artifacts directory.",
    )


class ReportConfig(_Model):
    clone_cost_branches: List[str] = Field(
        default_factory=list,
        description="Branches whose tip clone cost (git pack + LFS payload "
        "at the tip) to include in report.json, e.g. ['master', 'next']. "
        "Empty list reports just the default branch.",
    )


class MigrationConfig(_Model):
    source: str = Field(
        description="Repository to overhaul: URL or local path. "
        "Cloned with --mirror; the source itself is never touched."
    )
    output: str = Field(
        description="Directory name for the rewritten mirror. Must not exist. "
        "Artifacts land next to it in '<output>.artifacts/'."
    )
    lfs: LfsConfig = Field(default_factory=LfsConfig)
    purge: PurgeConfig = Field(default_factory=PurgeConfig)
    notebooks: NotebooksConfig = Field(default_factory=NotebooksConfig)
    refs: RefsConfig = Field(default_factory=RefsConfig)
    report: ReportConfig = Field(default_factory=ReportConfig)


def load_config(path: Path) -> MigrationConfig:
    data = json5.loads(Path(path).read_text())
    if isinstance(data, dict):
        data.pop("$schema", None)
    return MigrationConfig.model_validate(data)


def json_schema() -> dict:
    schema = MigrationConfig.model_json_schema()
    schema["title"] = "git-refit migration config"
    return schema
