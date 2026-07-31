from __future__ import annotations

from pathlib import Path

import pytest

from .fixture_repo import FixtureManifest, build_fixture


@pytest.fixture
def fixture_repo(tmp_path: Path) -> FixtureManifest:
    return build_fixture(tmp_path)
