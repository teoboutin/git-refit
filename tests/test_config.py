from __future__ import annotations

import json
from pathlib import Path

import pytest
from click.testing import CliRunner
from pydantic import ValidationError

from git_refit import config
from git_refit.cli import main

EXAMPLES = Path(__file__).resolve().parent.parent / "examples"
SCHEMA_FILE = Path(__file__).resolve().parent.parent / "schema" / "git-refit.schema.json"

MINIMAL = '{"source": "src.git", "output": "out.git"}'


def test_parse_size() -> None:
    assert config.parse_size("50K") == 50 * 1024
    assert config.parse_size("10M") == 10 * 1024**2
    assert config.parse_size("1G") == 1024**3
    assert config.parse_size("123") == 123
    with pytest.raises(ValueError):
        config.parse_size("big")


def test_minimal_config_defaults(tmp_path: Path) -> None:
    p = tmp_path / "c.jsonc"
    p.write_text(MINIMAL)
    cfg = config.load_config(p)
    assert cfg.source == "src.git" and cfg.output == "out.git"
    assert cfg.lfs.track == [] and cfg.purge.paths == []
    assert cfg.purge.blobs_bigger_than_bytes is None
    assert cfg.notebooks.strip_outputs is False
    assert cfg.refs.prune_nonstandard is True and cfg.refs.archive is True


def test_jsonc_comments_and_schema_key(tmp_path: Path) -> None:
    p = tmp_path / "c.jsonc"
    p.write_text("""{
      "$schema": "../schema/git-refit.schema.json",
      // the repo to overhaul
      "source": "src.git",
      "output": "out.git",
      "purge": {"blobs_bigger_than": "50K"},  // comments and trailing commas ok
    }""")
    cfg = config.load_config(p)
    assert cfg.purge.blobs_bigger_than_bytes == 50 * 1024


def test_unknown_key_rejected(tmp_path: Path) -> None:
    p = tmp_path / "c.jsonc"
    p.write_text('{"source": "s", "output": "o", "lsf": {}}')
    with pytest.raises(ValidationError):
        config.load_config(p)


def test_bare_extension_pattern_rejected(tmp_path: Path) -> None:
    p = tmp_path / "c.jsonc"
    p.write_text('{"source": "s", "output": "o", "lfs": {"track": [".gz"]}}')
    with pytest.raises(ValidationError):
        config.load_config(p)


def test_bad_size_rejected(tmp_path: Path) -> None:
    p = tmp_path / "c.jsonc"
    p.write_text('{"source": "s", "output": "o", "purge": {"blobs_bigger_than": "huge"}}')
    with pytest.raises(ValidationError):
        config.load_config(p)


def test_example_config_loads() -> None:
    cfg = config.load_config(EXAMPLES / "migration.jsonc")
    assert cfg.lfs.track  # example demonstrates LFS tracking


def test_committed_schema_is_current() -> None:
    assert json.loads(SCHEMA_FILE.read_text()) == config.json_schema(), (
        "schema/git-refit.schema.json is stale — regenerate with: "
        "git-refit schema -o schema/git-refit.schema.json"
    )


def test_schema_subcommand_prints_schema() -> None:
    result = CliRunner().invoke(main, ["schema"])
    assert result.exit_code == 0
    assert json.loads(result.output)["title"] == "git-refit migration config"
