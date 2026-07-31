from __future__ import annotations

import click

from . import __version__


@click.group()
@click.version_option(__version__, prog_name="git-refit")
def main() -> None:
    """Overhaul a git repository's history and move binaries to Git LFS.

    Every subcommand that rewrites history says so in its help text.
    Nothing is ever pushed automatically.
    """
