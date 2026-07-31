# git-refit

Overhaul a git repository's history — purge unwanted files, strip Jupyter
notebook outputs, move binaries to Git LFS — and verify the result. Like
refitting a ship: same vessel, better condition.

git-refit REWRITES HISTORY: every commit SHA changes and collaborators must
re-clone. It only ever operates on a fresh `--mirror` clone (the source is
never modified) and never pushes anything.

## Install

    python3 -m venv .venv && .venv/bin/pip install .

Requires git-lfs on PATH. git >= 2.40 is recommended (`diagnose` degrades
gracefully below that).

## Usage

Write a config (see `examples/migration.jsonc`; your editor validates it via
the `$schema` line against `schema/git-refit.schema.json`):

    git-refit run migration.jsonc

This produces `<output>/` (the rewritten mirror) and `<output>.artifacts/`:

| artifact             | contents                                                     |
|----------------------|--------------------------------------------------------------|
| `commit-map`         | every original commit SHA -> final SHA (all-zeros = deleted) |
| `pruned-refs.bundle` | pruned refs (e.g. Tuleap `refs/tlpr`) with their history     |
| `pruned-refs.json`   | which refs were bundled; refs bundles can't hold             |
| `report.json`        | sizes, stats, verification findings                          |

Keep the artifacts: the commit-map is the only record linking old SHAs
(in issues, PRs, docs) to the rewritten history. To restore pruned refs from
the bundle into a repo:

    git fetch pruned-refs.bundle '+refs/tlpr/*:refs/tlpr/*'

Other subcommands: `analyze` (largest blobs), `verify` (re-run the checks),
`diagnose` (why is this blob still raw?), `force-convert` (repair stragglers),
`schema` (emit the config JSON Schema). All take `--help`.

## Gotchas

- LFS patterns are CASE-SENSITIVE: `*.png` does not match `photo.PNG`.
- A bare extension like `.gz` matches nothing; the config validator rejects it.
- `notebooks.extra_keys` must match your commit-time nbstripout filter, or
  cleaned history won't be byte-identical to freshly-committed notebooks.
- Refs outside `refs/heads` and `refs/tags` are pruned by default because
  `git lfs migrate --everything` does not traverse them (they'd keep raw
  blobs alive). They're archived to the bundle first. `refs/replace` grafts
  are instead baked into the rewritten history.

## Publishing the result

    git -C <output> remote add newremote <url>
    git -C <output> lfs push --all newremote          # LFS objects FIRST
    git -C <output> push --mirror --no-verify newremote

LFS objects go first so no one can clone pointers whose content isn't
uploaded yet. `--no-verify` skips the pre-push hook that `git lfs migrate`
installed in the mirror: on a `--mirror` push that hook silently re-scans
the entire history (it looks like a hang on large repos) only to rediscover
the objects `lfs push --all` already uploaded. It is safe ONLY after
`git lfs push --all` has succeeded. On GitLab, unprotect branches/tags
before overwriting an existing repo, and run housekeeping afterwards to
reclaim space.

Troubleshooting large pushes over HTTPS: if the pack uploads to 100% and
the push then dies with `curl 18 transfer closed with outstanding read
data remaining`, a proxy/load balancer killed the connection while GitLab
was silently processing the received pack (this scales with object and
ref count, not upload speed — `http.postBuffer` will not help). First run
`git ls-remote` — the push often completed server-side anyway. Otherwise
push over SSH (no HTTP proxy timeout), or split the transaction: push
`master` first, then `refs/heads/*`, then `refs/tags/*`, then a final
`--mirror` to delete stale remote refs.

`unable to migrate objects to permanent storage` is server-side (Gitaly
failed to move the quarantined pack into the repo — usually disk space or
inodes on the storage node; check the gitaly log). Batching the push into
smaller transactions (`git for-each-ref --format='%(refname)' refs/heads
| xargs -n 30 git push -f --no-verify <remote>`) often gets through.

`deny updating a hidden ref` on the final `--mirror` push: successful
partial pushes created remote-tracking refs (`refs/remotes/<remote>/*`)
in the mirror, and `--mirror` then tries to push them. Delete them first:
`git for-each-ref --format='%(refname)' refs/remotes | xargs -r -n 1 git
update-ref -d`, then rerun the mirror push.

## Development

    .venv/bin/pip install -e '.[dev]'
    .venv/bin/pytest              # tests
    .venv/bin/ruff check .        # lint
    .venv/bin/ruff format .       # format

CI (`.gitlab-ci.yml`) runs lint + format check + the test suite. See
`CLAUDE.md` for the project's design rules.
