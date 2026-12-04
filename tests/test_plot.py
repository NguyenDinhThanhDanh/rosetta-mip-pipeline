"""Tests for mip.plot: unit display and that a plot file is produced."""

import pandas as pd

from mip.clean import clean
from mip.compare import compare_datasets
from mip.plot import (
    display_unit,
    plot_comparison_ratio,
    plot_comparison_scatter,
    plot_comparison_timeseries,
    plot_density,
)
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


def comparison_frames():
    """Small comparison outputs built with mip.compare, for the plot tests."""
    index = pd.date_range("2020-01-01T10:00", periods=30, freq="1min", tz="UTC")
    mip = pd.DataFrame({"N": 110.0, "MODE": "LDL FULL"}, index=index)
    cc_index = pd.date_range("2020-01-01T10:00", periods=180, freq="10s", tz="UTC")
    cc = pd.DataFrame({"P": 100.0}, index=cc_index)
    windows, points, _ = compare_datasets(
        mip, cc, {"value": "N", "mode": "MODE"}, {"value": "P"}, "10min", 3, "30s"
    )
    return mip, cc, windows, points


def is_png(path):
    return path.exists() and path.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"


def test_comparison_plots_are_written(tmp_path):
    mip, cc, windows, points = comparison_frames()
    assert is_png(
        plot_comparison_timeseries(mip["N"], cc["P"], "CM^-3", tmp_path / "t.png")
    )
    assert is_png(plot_comparison_ratio(windows, points, "10min", tmp_path / "r.png"))
    assert is_png(plot_comparison_scatter(windows, points, "CM^-3", tmp_path / "s.png"))


def test_comparison_plots_handle_no_overlap(tmp_path):
    _mip, _cc, windows, points = comparison_frames()
    empty_windows = windows.iloc[0:0]
    no_match = points.assign(crosscal=float("nan"))
    assert is_png(
        plot_comparison_ratio(empty_windows, no_match, "10min", tmp_path / "r.png")
    )
    assert is_png(
        plot_comparison_scatter(empty_windows, no_match, "CM^-3", tmp_path / "s.png")
    )
