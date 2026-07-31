from __future__ import annotations

import json
from pathlib import Path

import click

from . import __version__
from . import analyze as analyze_mod
from . import config as config_mod
from . import verify as verify_mod


@click.group()
@click.version_option(__version__, prog_name="git-refit")
def main() -> None:
    """Overhaul a git repository's history and move binaries to Git LFS.

    Every subcommand that rewrites history says so in its help text.
    Nothing is ever pushed automatically.
    """


@main.command()
@click.option("-o", "--output", "out_file", type=click.Path(path_type=Path),
              default=None, help="Write the schema to a file instead of stdout.")
def schema(out_file: "Path | None") -> None:
    """Print (or write) the JSON Schema for migration config files."""
    text = json.dumps(config_mod.json_schema(), indent=2) + "\n"
    if out_file:
        out_file.write_text(text)
        click.echo(f"wrote {out_file}")
    else:
        click.echo(text, nl=False)


@main.command()
@click.argument("repo", type=click.Path(exists=True, file_okay=False, path_type=Path))
@click.option("--config", "config_file", required=True,
              type=click.Path(exists=True, path_type=Path),
              help="Migration config whose lfs.track / notebooks settings to verify against.")
def verify(repo: Path, config_file: Path) -> None:
    """Verify REPO: no raw blob where LFS pointers are expected, no notebook outputs."""
    cfg = config_mod.load_config(config_file)
    failed = False
    lfs_result = verify_mod.find_raw_lfs_blobs(repo, cfg.lfs.track)
    click.echo(f"LFS scan: {lfs_result.checked} matching blob(s) checked, "
               f"{len(lfs_result.findings)} raw")
    for f in lfs_result.findings:
        click.echo(f"  RAW BLOB: {f.path}  ({f.sha[:10]})")
    failed = failed or not lfs_result.ok
    if cfg.notebooks.strip_outputs:
        nb_result = verify_mod.find_notebooks_with_outputs(repo)
        click.echo(f"notebook scan: {nb_result.checked} notebook blob(s) checked, "
                   f"{len(nb_result.findings)} with outputs")
        for f in nb_result.findings:
            click.echo(f"  STILL HAS OUTPUTS: {f.path}  ({f.sha[:10]})")
        failed = failed or not nb_result.ok
    if failed:
        raise SystemExit(1)
    click.echo("OK")


@main.command()
@click.argument("repo", type=click.Path(exists=True, file_okay=False, path_type=Path))
@click.option("-n", "top", default=30, show_default=True,
              help="How many blobs to list.")
def analyze(repo: Path, top: int) -> None:
    """List the largest blobs anywhere in REPO's history."""
    for blob in analyze_mod.largest_blobs(repo, top=top):
        click.echo(f"{analyze_mod.human_size(blob.size):>10}  {blob.path}")
