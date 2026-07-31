from __future__ import annotations

import json
from pathlib import Path

import click

from . import __version__
from . import config as config_mod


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
