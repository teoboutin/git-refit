from __future__ import annotations

import json
from pathlib import Path

import click

from . import __version__, filter_worker, gitutil
from . import analyze as analyze_mod
from . import config as config_mod
from . import diagnose as diagnose_mod
from . import pipeline as pipeline_mod
from . import verify as verify_mod
from .stages import repack as repack_stage


@click.group()
@click.version_option(__version__, prog_name="git-refit")
def main() -> None:
    """Overhaul a git repository's history and move binaries to Git LFS.

    Every subcommand that rewrites history says so in its help text.
    Nothing is ever pushed automatically.
    """


@main.command()
@click.argument("config_file", type=click.Path(exists=True, path_type=Path))
@click.option("--yes", is_flag=True, help="Skip the confirmation prompt.")
def run(config_file: Path, yes: bool) -> None:
    """Run the full migration described by CONFIG_FILE.

    REWRITES ALL HISTORY of a fresh mirror clone (the source repository is
    never modified). Nothing is pushed automatically."""
    cfg = config_mod.load_config(config_file)
    click.echo(f"About to mirror and REWRITE ALL HISTORY of: {cfg.source}")
    if cfg.lfs.track:
        click.echo(f"  LFS tracking: {', '.join(cfg.lfs.track)}")
    if not yes:
        reply = click.prompt(f"Type the output name to confirm ({cfg.output})")
        if reply != cfg.output:
            raise click.ClickException("confirmation did not match — aborting")
    try:
        report = pipeline_mod.run_migration(cfg, Path.cwd(), log=click.echo)
    except pipeline_mod.RefitError as exc:
        raise click.ClickException(str(exc)) from exc
    before = report.size_before["disk_bytes"]
    after = report.size_after["disk_bytes"]
    click.echo(f"\nRewritten mirror: {report.output}")
    click.echo(f"Artifacts:        {report.artifacts}")
    click.echo(f"On-disk size:     {before} -> {after} bytes")
    pack = report.clone_cost["pack_bytes"]
    for ref, cost in report.clone_cost["branches"].items():
        if cost is None:
            click.echo(f"Clone cost {ref}: (branch not found)")
            continue
        click.echo(
            f"Clone cost {ref}: {analyze_mod.human_size(pack)} pack "
            f"+ {analyze_mod.human_size(cost['lfs_bytes'])} LFS at tip "
            f"({cost['lfs_files']} objects) "
            f"= {analyze_mod.human_size(cost['clone_bytes'])}"
        )
    if not report.ok:
        click.echo(
            "\nVERIFICATION FAILED — do NOT publish this mirror. "
            "Findings are listed in report.json; investigate with "
            "'git-refit diagnose'.",
            err=True,
        )
        raise SystemExit(1)
    click.echo(
        "\nAll commit SHAs changed — collaborators must re-clone, not pull.\n"
        "\n"
        "NOTE: 'git lfs migrate' installed LFS hooks in the mirror; the\n"
        "pre-push hook silently re-scans ALL history on a --mirror push,\n"
        "which looks like a hang on large repos. Push LFS objects first,\n"
        "then skip the (now redundant) hook:\n"
        "\n"
        "To publish to a NEW remote:\n"
        "  git remote add newremote <new-url>\n"
        "  git lfs push --all newremote        # upload LFS objects FIRST\n"
        "  git push --mirror --no-verify newremote\n"
        "\n"
        "(--no-verify is safe only AFTER 'git lfs push --all' succeeded.)\n"
        "Pushing back to the ORIGINAL remote requires force-push rights and "
        "coordination."
    )


@main.command()
@click.option(
    "-o",
    "--output",
    "out_file",
    type=click.Path(path_type=Path),
    default=None,
    help="Write the schema to a file instead of stdout.",
)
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
@click.option(
    "--config",
    "config_file",
    required=True,
    type=click.Path(exists=True, path_type=Path),
    help="Migration config whose lfs.track / notebooks settings to verify against.",
)
def verify(repo: Path, config_file: Path) -> None:
    """Verify REPO: no raw blob where LFS pointers are expected, no notebook outputs."""
    cfg = config_mod.load_config(config_file)
    failed = False
    lfs_result = verify_mod.find_raw_lfs_blobs(repo, cfg.lfs.track)
    click.echo(
        f"LFS scan: {lfs_result.checked} matching blob(s) checked, {len(lfs_result.findings)} raw"
    )
    for f in lfs_result.findings:
        click.echo(f"  RAW BLOB: {f.path}  ({f.sha[:10]})")
    failed = failed or not lfs_result.ok
    if cfg.notebooks.strip_outputs:
        nb_result = verify_mod.find_notebooks_with_outputs(repo)
        click.echo(
            f"notebook scan: {nb_result.checked} notebook blob(s) checked, "
            f"{len(nb_result.findings)} with outputs"
        )
        for f in nb_result.findings:
            click.echo(f"  STILL HAS OUTPUTS: {f.path}  ({f.sha[:10]})")
        failed = failed or not nb_result.ok
    if failed:
        raise SystemExit(1)
    click.echo("OK")


@main.command()
@click.argument("repo", type=click.Path(exists=True, file_okay=False, path_type=Path))
@click.option("-n", "top", default=30, show_default=True, help="How many blobs to list.")
def analyze(repo: Path, top: int) -> None:
    """List the largest blobs anywhere in REPO's history."""
    for blob in analyze_mod.largest_blobs(repo, top=top):
        click.echo(f"{analyze_mod.human_size(blob.size):>10}  {blob.path}")


@main.command()
@click.argument("repo", type=click.Path(exists=True, file_okay=False, path_type=Path))
@click.argument("shas", nargs=-1, required=True)
def diagnose(repo: Path, shas: "tuple[str, ...]") -> None:
    """Explain why the given blob SHAS were (or weren't) migrated to LFS."""
    for sha_prefix in shas:
        try:
            prov = diagnose_mod.blob_provenance(repo, sha_prefix)
        except Exception as exc:  # unknown object, ambiguous prefix, ...
            click.echo(f"### {sha_prefix}: {exc}")
            continue
        click.echo(f"### blob {prov.sha}")
        click.echo(f"  content: {'LFS pointer' if prov.is_pointer else 'RAW'}")
        click.echo(f"  introduced by: {prov.commit or '?'}  path: {prov.path or '?'}")
        click.echo(f"  reachable from {len(prov.reaching_refs)} ref(s):")
        for ref in prov.reaching_refs[:25]:
            click.echo(f"    {ref}")
        if prov.attrs is not None:
            click.echo(f"  attributes at that commit:\n    {prov.attrs}")
        else:
            click.echo("  attributes: (needs git >= 2.40 for check-attr --source)")
        if prov.gitattributes_files:
            click.echo(
                "  .gitattributes files in that tree: " + ", ".join(prov.gitattributes_files)
            )


@main.command("force-convert")
@click.argument("repo", type=click.Path(exists=True, file_okay=False, path_type=Path))
@click.option(
    "--track",
    "patterns",
    multiple=True,
    required=True,
    help="Glob pattern of paths to convert (repeatable).",
)
@click.option("--yes", is_flag=True, help="Skip the confirmation prompt.")
def force_convert(repo: Path, patterns: "tuple[str, ...]", yes: bool) -> None:
    """Force-convert raw blobs matching --track patterns into LFS pointers.

    REWRITES HISTORY of REPO in place (also bakes in and removes any
    refs/replace refs). Use to repair stragglers 'git lfs migrate' left raw."""
    raw = verify_mod.find_raw_lfs_blobs(repo, list(patterns))
    if not raw.findings:
        click.echo("nothing to do — no matching raw blobs.")
        return
    click.echo(
        f"{len(raw.findings)} raw blob(s) will be converted; this rewrites history in place."
    )
    if not yes and not click.confirm("Proceed?"):
        raise click.ClickException("aborted")
    objdir = Path(gitutil.git_out(repo, "rev-parse", "--absolute-git-dir")) / "lfs" / "objects"
    stats = filter_worker.run_filter(
        repo, raw_ids=sorted({f.sha for f in raw.findings}), lfs_objdir=objdir
    )
    repack_stage.repack(repo)
    click.echo(f"converted {stats['pointers_written']} blob version(s).")
