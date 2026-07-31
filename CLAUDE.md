# git-refit — project directions

Tool that rewrites a git repository's history (on a fresh `--mirror` clone):
purges files, strips Jupyter notebook outputs via nbstripout, migrates
binaries to Git LFS, verifies the result, and emits artifacts (commit-map,
pruned-refs bundle, report.json). Built to migrate CEA's TRUST/TrioCFD repos
from Tuleap to self-hosted GitLab, designed to be project-agnostic.

## Commands

```bash
.venv/bin/pip install -e '.[dev]'   # setup (venv lives in .venv/)
.venv/bin/pytest                    # full test suite (~15 s)
.venv/bin/ruff check .              # lint (must be clean)
.venv/bin/ruff format .             # format (line length 100)
.venv/bin/git-refit --help          # the CLI
```

External requirements: git (>= 2.40 for full `diagnose`), git-lfs on PATH.

## Layout

- `src/git_refit/gitutil.py` — all git subprocess plumbing
- `src/git_refit/stages/` — pipeline stages (refs, rewrite, lfs, repack);
  plain functions taking (repo path, config)
- `src/git_refit/filter_worker.py` — blob transforms + `python -m` worker that
  runs git-filter-repo as a library
- `src/git_refit/pipeline.py` — orchestration; `cli.py` — click subcommands
- `tests/fixture_repo.py` — factory building a repo with every known
  migration pathology; the end-to-end test in `test_pipeline.py` is the
  ground truth for behavior

## Hard rules

- **Never build shell pipelines** (`sh -c "a | b"`). Connect subprocesses via
  `Popen` in `gitutil` (see `iter_blobs`). The bash predecessor died of
  SIGPIPE-under-pipefail; this rule is why the port exists.
- **git-filter-repo runs only inside the worker subprocess**
  (`python -m git_refit.filter_worker <job.json>`), never in-process — it
  chdirs, keeps global state, and calls sys.exit.
- **Fixture binaries are committed via plumbing** (`hash-object --no-filters`
  + `update-index --cacheinfo`) so a system/global git-lfs install can never
  clean-filter them. Branch switches in the factory need `checkout -f` for
  the same reason. Never "simplify" this to `git add`.
- **Config models**: `extra="forbid"` everywhere; option docs live in pydantic
  `description=` fields. After ANY config model change, regenerate the schema
  (`git-refit schema -o schema/git-refit.schema.json`) — a test fails
  otherwise.
- **LFS patterns are case-sensitive by design** (`*.png` ≠ `photo.PNG`);
  tests encode this — don't "fix" it.
- Don't enable ruff's `UP` rules: pydantic evaluates annotations at runtime
  and the Python floor is 3.9 (see pyproject comment).
- TDD: write/adjust the test first; every logical change gets its own
  conventional commit (`feat:`/`fix:`/`test:`/`docs:`/`chore:`).
- Never push, never tag, never touch repos outside this directory
  (the workspace above contains real migration mirrors) unless explicitly
  asked.

## Context

The old bash scripts live one directory up (`../migrate.sh` etc.) and are
retired reference material. Tuleap→GitLab metadata migration (PRs, trackers)
is a separate future tool: see `docs/notes/forge-metadata-migration-notes.md`
— the commit-map artifact is the contract between that tool and this one.
