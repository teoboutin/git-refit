"""Publish a migrated mirror to a remote, robustly.

Encodes the push sequence that survives fragile GitLab installations
(reverse-proxy response timeouts, tight Gitaly storage, LFS pre-push hook
stalls):

1. LFS objects first ('git lfs push --all') — nobody can clone pointers
   whose content is missing, and the big bytes go to LFS storage before
   any large git transaction starts.
2. Branches, then tags, pushed in small batches so each server-side
   transaction stays under proxy timeouts and Gitaly quarantine limits.
   A failed batch is retried ref-by-ref to isolate the culprits.
3. With force=True only: local remote-tracking refs are deleted (a
   --mirror push would try to push them and GitLab denies hidden refs),
   then a final 'git push --mirror' deletes stale remote refs.
4. The remote's heads/tags are verified against the local mirror.

By default nothing is forced or deleted (suitable for a fresh, empty
remote): pushes are create/fast-forward only, and the --mirror pass is
skipped entirely because 'git push --mirror' inherently force-updates
and deletes. Publishing over a remote that already has (unrelated)
history requires force=True.

All git pushes use --no-verify: the git-lfs pre-push hook re-scans the
entire history on every push (it looks like a hang), and step 1 already
uploaded everything. Pushes go to the remote's URL directly so git does
not (re)create tracking refs.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Iterator, List, Sequence

from . import gitutil


@dataclass
class PublishResult:
    lfs_objects: int = 0
    branches_pushed: int = 0
    tags_pushed: int = 0
    failed_refs: List[str] = field(default_factory=list)
    mirror_ok: bool = False
    mismatches: List[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return self.mirror_ok and not self.failed_refs and not self.mismatches


def _chunks(seq: Sequence[str], size: int) -> Iterator[List[str]]:
    for start in range(0, len(seq), size):
        yield list(seq[start : start + size])


def _list_refs(repo: Path, namespace: str) -> List[str]:
    out = gitutil.git_out(repo, "for-each-ref", "--format=%(refname)", namespace)
    return out.splitlines() if out else []


def _push_refs(
    repo: Path, url: str, refs: List[str], log: Callable[[str], None], force: bool
) -> List[str]:
    """Push refs to url, hooks skipped. Returns the refs that were
    rejected; a failed multi-ref batch is retried one ref at a time so a
    single bad ref cannot sink its whole batch."""
    args = ["push", "--no-verify"] + (["--force"] if force else []) + [url, *refs]
    proc = gitutil.run_git(repo, *args, check=False)
    if proc.returncode == 0:
        return []
    if len(refs) == 1:
        detail = proc.stderr.decode(errors="replace").strip().splitlines()
        log(f"  REJECTED {refs[0]}: {detail[-1] if detail else 'unknown error'}")
        return list(refs)
    log(f"  batch of {len(refs)} failed — retrying ref-by-ref to isolate")
    failed: List[str] = []
    for ref in refs:
        failed += _push_refs(repo, url, [ref], log, force)
    return failed


def _verify(repo: Path, url: str) -> List[str]:
    """Compare local refs/heads+refs/tags with the remote's."""
    local = {}
    out = gitutil.git_out(
        repo, "for-each-ref", "--format=%(objectname) %(refname)", "refs/heads", "refs/tags"
    )
    for line in out.splitlines():
        sha, ref = line.split()
        local[ref] = sha
    remote = {}
    for line in gitutil.git_out(repo, "ls-remote", url).splitlines():
        sha, _, ref = line.partition("\t")
        if ref.startswith(("refs/heads/", "refs/tags/")) and not ref.endswith("^{}"):
            remote[ref] = sha
    mismatches = []
    for ref in sorted(set(local) | set(remote)):
        if local.get(ref) != remote.get(ref):
            mismatches.append(
                f"{ref}: local {local.get(ref, '(absent)')[:10]} "
                f"!= remote {remote.get(ref, '(absent)')[:10]}"
            )
    return mismatches


def publish(
    repo: Path,
    remote: str,
    batch_size: int = 30,
    force: bool = False,
    log: Callable[[str], None] = print,
) -> PublishResult:
    url_proc = gitutil.run_git(repo, "remote", "get-url", "--push", remote, check=False)
    if url_proc.returncode != 0:
        raise gitutil.GitError(
            f"no remote named {remote!r} in {repo} — add it first: "
            f"git -C {repo} remote add {remote} <url>"
        )
    url = url_proc.stdout.decode().strip()
    result = PublishResult()

    lfs_out = gitutil.git_out(repo, "lfs", "ls-files", "--all", check=False)
    result.lfs_objects = len(lfs_out.splitlines()) if lfs_out else 0
    if result.lfs_objects:
        log(f"Pushing {result.lfs_objects} LFS object version(s) first …")
        gitutil.run_git(repo, "lfs", "push", "--all", remote)  # fatal on failure
    else:
        log("No LFS objects tracked — skipping LFS push.")

    heads = _list_refs(repo, "refs/heads")
    log(f"Pushing {len(heads)} branch(es) in batches of {batch_size} …")
    for chunk in _chunks(heads, batch_size):
        result.failed_refs += _push_refs(repo, url, chunk, log, force)
    result.branches_pushed = len(heads) - sum(
        r.startswith("refs/heads/") for r in result.failed_refs
    )

    tags = _list_refs(repo, "refs/tags")
    log(f"Pushing {len(tags)} tag(s) in batches of {batch_size} …")
    for chunk in _chunks(tags, batch_size):
        result.failed_refs += _push_refs(repo, url, chunk, log, force)
    result.tags_pushed = len(tags) - sum(r.startswith("refs/tags/") for r in result.failed_refs)

    if force:
        tracking = _list_refs(repo, "refs/remotes")
        if tracking:
            log(f"Deleting {len(tracking)} local remote-tracking ref(s) before --mirror …")
            for ref in tracking:
                gitutil.run_git(repo, "update-ref", "-d", ref)
        log("Final --mirror pass (deletes stale remote refs) …")
        mirror = gitutil.run_git(
            repo, "push", "--force", "--no-verify", "--mirror", url, check=False
        )
        result.mirror_ok = mirror.returncode == 0
        if not result.mirror_ok:
            detail = mirror.stderr.decode(errors="replace").strip().splitlines()
            log(f"  --mirror pass failed: {detail[-1] if detail else 'unknown error'}")
    else:
        # 'git push --mirror' inherently force-updates and deletes remote
        # refs, so without --force it must not run at all.
        log("Skipping stale-ref deletion pass (only done with --force).")
        result.mirror_ok = True

    log("Verifying remote refs against the local mirror …")
    result.mismatches = _verify(repo, url)
    for mismatch in result.mismatches:
        log(f"  MISMATCH {mismatch}")
    if not force and (result.failed_refs or result.mismatches):
        log(
            "hint: rejections/mismatches with an already-populated remote are "
            "expected without --force — re-run with --force to overwrite it."
        )
    return result
