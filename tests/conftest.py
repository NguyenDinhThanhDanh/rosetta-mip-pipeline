"""Shared test helpers."""

import shutil
from pathlib import Path

import pytest

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture
def fixture_copy(tmp_path: Path) -> Path:
    """A writable copy of the fixture folder, so a test can corrupt files safely."""
    target = tmp_path / "fixtures"
    shutil.copytree(FIXTURES, target)
    return target
