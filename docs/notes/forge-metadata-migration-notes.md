# Notes: migrating forge metadata (PRs, trackers) from Tuleap to GitLab

Research notes from the planning discussion for the git-history/LFS migration tool
(2026-07-31). This topic is **out of scope** for the git-side tool — it belongs to a
future dedicated tool talking to both forges' REST APIs. Kept here so the findings and
sources aren't lost. Move this file into the future tool-suite docs when it exists.

## Pull request history

### Refs: analogous namespaces, but not a migration path

- Tuleap creates `refs/tlpr/<id>/head` per pull request (since Tuleap 10.2).
  Tuleap-managed, read-only for users.
- GitLab has the analog: `refs/merge-requests/<iid>/head` (plus `/merge` for CI).
- **Transplanting refs does not work**: GitLab's MR refs are *derived from* MR records
  in its database — pushing to `refs/merge-requests/*` creates/updates nothing
  (see GitLab issue #215432). GitLab even deletes head refs 14 days after an MR is
  closed/merged, so it doesn't treat them as durable archives itself.
- Keeping `refs/tlpr/*` through the LFS migration also fights it: `git lfs migrate
  --everything` does not traverse that namespace, so blobs reachable only from those
  refs stay raw and fail verification. Hence the tool prunes them (optionally
  archiving to a bundle first).

### The viable path: API to API

- Tuleap REST API exposes pull requests with metadata, timeline, and comments.
- GitLab fidelity limits:
  - **Issues API accepts `created_at` on creation** (requires administrator or
    project/group-owner rights — available on self-hosted). Notes API likewise.
  - **MR creation API does NOT accept `created_at`**; an imported MR bears the import
    date/user. Original author only via `sudo` impersonation (all authors must exist
    as users) or a metadata banner in the description. MRs also need live branches,
    which merged/closed historical PRs don't have.
- Common archival pattern for a dead forge: **import PRs as labeled issues**
  (faithful dates and comment threads) rather than as fake MRs.
- **No existing Tuleap→GitLab migration tool found** (2026-07). Tuleap ships a GitLab
  *integration* (cross-referencing/sync) and a Jira→Tuleap importer — traffic in the
  wrong direction. Building this would likely be a first, with real reach inside CEA.

## Tracker (issue) migration

- Export side is fully covered: Tuleap REST API (artifacts with full changeset
  history) or project XML export.
- Import side: GitLab Issues API (`created_at`, labels, assignees), Notes API for
  comments, uploads API for attachments. GitLab's built-in CSV import is
  title+description only — inadequate.
- The hard parts are **mapping**, not plumbing: custom tracker fields → labels /
  description tables; Tuleap users → GitLab users; cross-references between
  artifacts; workflow states GitLab can't represent.

## Contract with the git-side tool

Two artifacts the git-side migration tool must emit for a future metadata importer
(cheap to produce during migration, impossible to reconstruct after):

1. **Commit map** (old SHA → new SHA), as produced by `git filter-repo` — PR/issue
   text is full of commit references that the history rewrite invalidates.
2. **Bundle of pruned refs** (`refs/tlpr/*` etc.) — the PR head history, set aside
   rather than destroyed.

## Sources

- Tuleap story #11477 — dedicated refs for pull requests:
  https://tuleap.net/plugins/tracker/?aid=11477
- Tuleap pull request docs: https://docs.tuleap.com/user-guide/code-review/pullrequest.html
- Tuleap 10.2 release notes (refs/tlpr introduction):
  https://www.tuleap.org/resources/release-notes/tuleap-10-2
- GitLab MR docs (head refs, 14-day ref deletion):
  https://docs.gitlab.com/user/project/merge_requests/
- GitLab issue #215432 — pushing to refs/merge-requests does nothing:
  https://gitlab.com/gitlab-org/gitlab/-/issues/215432
- GitLab Issues API (`created_at` parameter, rights required):
  https://docs.gitlab.com/api/issues/
- GitLab Merge Requests API: https://docs.gitlab.com/api/merge_requests/
- Tuleap–GitLab integration (not migration):
  https://www.tuleap.com/tuleap-gitlab-integration-why-and-how-to-use-it/
- Tuleap Jira import (reverse direction):
  https://www.tuleap.com/migrate-your-jira-issues-to-tuleap-with-complete-autonomy/
