"""Shared test helpers."""

import shutil
from pathlib import Path

import pytest

from mip import reader

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture
def fixture_copy(tmp_path: Path) -> Path:
    """A writable copy of the fixture folder, so a test can corrupt files safely."""
    target = tmp_path / "fixtures"
    shutil.copytree(FIXTURES, target)
    return target


@pytest.fixture(params=reader.BACKENDS)
def backend(request: pytest.FixtureRequest) -> str:
    """Runs a test once per reader backend. "cpp" is skipped if not built
    (CI builds it and checks that it imports, so there it always runs)."""
    if request.param == "cpp" and reader._fastreader is None:
        pytest.skip("C++ reader not built (pip install -e .)")
    return request.param
