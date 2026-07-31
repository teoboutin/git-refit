from __future__ import annotations

import json
from pathlib import Path

from git_refit import gitutil
from git_refit.stages import refs as refs_stage

from .fixture_repo import FixtureManifest


def test_matching_and_nonstandard(fixture_repo: FixtureManifest) -> None:
    m = fixture_repo
    assert refs_stage.matching_refs(m.mirror, ["refs/tlpr"]) == [m.tlpr_ref]
    assert refs_stage.matching_refs(m.mirror, []) == []
    ns = refs_stage.nonstandard_refs(m.mirror)
    assert ns == [m.tlpr_ref]  # replace refs excluded, heads/tags excluded


def test_archive_and_delete(fixture_repo: FixtureManifest, tmp_path: Path) -> None:
    m = fixture_repo
    bundle = tmp_path / "pruned-refs.bundle"
    sidecar = tmp_path / "pruned-refs.json"
    refs_stage.archive_refs(m.mirror, [m.tlpr_ref], bundle, sidecar)

    heads = gitutil.git_out(None, "bundle", "list-heads", str(bundle))
    assert m.tlpr_ref in heads
    meta = json.loads(sidecar.read_text())
    assert meta["bundled"] == [m.tlpr_ref]
    assert meta["not_bundled"] == {}

    refs_stage.delete_refs(m.mirror, [m.tlpr_ref])
    assert refs_stage.matching_refs(m.mirror, ["refs/tlpr"]) == []

    # the bundle is a valid fetch source: the tlpr history is recoverable
    # (clone's default refspec ignores non-standard namespaces, so restoring
    # takes an explicit refspec — this is the documented recovery command)
    rescue = tmp_path / "rescue"
    gitutil.run_git(None, "init", "--bare", "-q", str(rescue))
    gitutil.run_git(rescue, "fetch", str(bundle), "+refs/tlpr/*:refs/tlpr/*")
    tip = gitutil.git_out(rescue, "rev-parse", "--verify", m.tlpr_ref)
    assert len(tip) == 40
