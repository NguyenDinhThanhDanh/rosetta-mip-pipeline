"""Tests for mip.plot: unit display and that a plot file is produced."""

from mip.clean import clean
from mip.plot import display_unit, plot_density
from mip.reader import read_table
from mip.resample import resample
from tests.conftest import FIXTURES


def test_known_unit_is_formatted():
    assert display_unit("CM^-3") == "cm$^{-3}$"


def test_unknown_unit_is_shown_unchanged():
    assert display_unit("S") == "S"


def test_plot_written_from_fixture(tmp_path):
    df, label = read_table(FIXTURES / "tiny.lbl", "UTC_TIME")
    cleaned, _ = clean(df, label.columns, "VALUE", quality_columns=["QUALITY"])
    stats = resample(cleaned, "VALUE", "10min")
    path = plot_density(
        cleaned, stats, "10min", "VALUE", "CM^-3", "TEST", tmp_path / "p.png"
    )
    assert path.exists()
    assert path.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"  # PNG file signature
