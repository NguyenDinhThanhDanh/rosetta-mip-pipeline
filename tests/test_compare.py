"""Tests for mip.compare: alignment, matching and metrics on synthetic series."""

import math

import pandas as pd
import pytest

from mip.compare import (
    WINDOW_COLUMNS,
    add_ratio_columns,
    align_windows,
    compare_datasets,
    match_points,
    summarize,
    summarize_groups,
    window_mode,
)
from mip.resample import resample


def series(times: list[str], values: list[float], name: str = "N") -> pd.Series:
    index = pd.to_datetime(times, utc=True, format="ISO8601")
    return pd.Series(values, index=index, name=name)


def stats(times: list[str], values: list[float]) -> pd.DataFrame:
    """resample() output for a small series, 10-minute windows."""
    return resample(series(times, values).to_frame(), "N", "10min")


# --- Window alignment ------------------------------------------------------


def test_known_ten_percent_offset_gives_ratio_1_1():
    times = ["2020-01-01T10:00:00", "2020-01-01T10:01:00", "2020-01-01T10:02:00"]
    mip = stats(times, [110.0, 220.0, 330.0])
    cc = stats(times, [100.0, 200.0, 300.0])
    kept, _ = align_windows(mip, cc, min_count=3)
    out = add_ratio_columns(kept, "mip_mean", "crosscal_mean")
    assert out["ratio"].tolist() == [1.1]  # 220 / 200, exactly
    assert out["difference"].tolist() == [20.0]
    assert out["log10_ratio"].iloc[0] == pytest.approx(math.log10(1.1))


def test_point_at_window_boundary_goes_to_next_window():
    times = ["2020-01-01T10:05:00", "2020-01-01T10:10:00"]
    kept, _ = align_windows(stats(times, [1.0, 2.0]), stats(times, [1.0, 2.0]), 1)
    assert kept.index.tolist() == [
        pd.Timestamp("2020-01-01T10:00", tz="UTC"),
        pd.Timestamp("2020-01-01T10:10", tz="UTC"),  # 10:10 opens this window
    ]
    assert kept["mip_count"].tolist() == [1, 1]


def test_windows_below_min_count_are_excluded_and_counted():
    mip = stats(
        [
            "2020-01-01T10:00:00",
            "2020-01-01T10:01:00",
            "2020-01-01T10:02:00",
            "2020-01-01T10:10:00",
        ],
        [1.0, 1.0, 1.0, 1.0],
    )
    cc = stats(
        [
            "2020-01-01T10:00:00",
            "2020-01-01T10:01:00",
            "2020-01-01T10:02:00",
            "2020-01-01T10:10:00",
            "2020-01-01T10:20:00",
        ],
        [1.0, 1.0, 1.0, 1.0, 1.0],
    )
    kept, counts = align_windows(mip, cc, min_count=3)
    assert len(kept) == 1  # only 10:00 has 3 points on both sides
    assert counts == {
        "windows_with_mip": 2,
        "windows_with_crosscal": 3,
        "windows_with_both": 2,
        "excluded_below_min_count": 1,  # 10:10: one point each
        "windows_compared": 1,
    }


def test_no_overlap_gives_empty_result_not_a_crash(caplog):
    mip = stats(["2020-01-01T10:00:00"], [1.0])
    cc = stats(["2020-01-02T10:00:00"], [1.0])
    with caplog.at_level("WARNING", logger="mip.compare"):
        kept, counts = align_windows(mip, cc, min_count=1)
    assert "no window has at least 1 points in both datasets" in caplog.text
    assert kept.empty
    assert counts["windows_with_both"] == 0
    assert counts["windows_compared"] == 0
    out = add_ratio_columns(kept, "mip_mean", "crosscal_mean")
    assert summarize(out, "mip_mean", "crosscal_mean") == {"n": 0}


# --- Point matching --------------------------------------------------------


def test_point_outside_tolerance_is_not_matched_but_counted():
    mip = series(["2020-01-01T10:00:00", "2020-01-01T11:00:00"], [10.0, 20.0])
    cc = series(["2020-01-01T10:00:10", "2020-01-01T11:01:00"], [9.0, 19.0])
    matched, counts = match_points(mip, cc, "30s")
    assert matched["crosscal"].tolist()[0] == 9.0  # 10 s away: matched
    assert math.isnan(matched["crosscal"].tolist()[1])  # 60 s away: not matched
    assert counts == {"mip_points": 2, "matched": 1, "unmatched": 1}
    assert len(matched) == 2  # the unmatched point is kept, not dropped


def test_no_point_matched_gives_a_warning(caplog):
    mip = series(["2020-01-01T10:00:00"], [10.0])
    cc = series(["2020-01-02T10:00:00"], [9.0])
    with caplog.at_level("WARNING", logger="mip.compare"):
        _, counts = match_points(mip, cc, "30s")
    assert counts == {"mip_points": 1, "matched": 0, "unmatched": 1}
    assert "no MIP point has a cross-calibrated point within 30s" in caplog.text


def test_nearest_point_is_chosen_on_either_side():
    mip = series(["2020-01-01T10:00:00"], [10.0])
    cc = series(["2020-01-01T09:59:58", "2020-01-01T10:00:05"], [1.0, 2.0])
    matched, _ = match_points(mip, cc, "30s")
    assert matched["crosscal"].iloc[0] == 1.0  # 2 s before beats 5 s after
    assert matched["crosscal_time"].iloc[0] == pd.Timestamp(
        "2020-01-01T09:59:58", tz="UTC"
    )


# --- Mode and summaries ----------------------------------------------------


def test_window_mode_uses_ldl_sdl_prefix_only():
    modes = series(
        [
            "2020-01-01T10:00:00",
            "2020-01-01T10:01:00",
            "2020-01-01T10:10:00",
            "2020-01-01T10:20:00",
            "2020-01-01T10:21:00",
        ],
        ["LDL FULL", "LDL_Full", "SDL_AntiPhased", "LDL FULL", "SDL_E1"],
    )
    assert window_mode(modes, "10min").tolist() == ["LDL", "SDL", "mixed"]


def test_summary_ratio_quartiles_and_correlations():
    df = pd.DataFrame(
        {"a": [10.0, 20.0, 40.0, 80.0], "b": [10.0, 10.0, 20.0, 40.0]},
        index=pd.date_range("2020-01-01", periods=4, freq="h", tz="UTC"),
    )
    s = summarize(add_ratio_columns(df, "a", "b"), "a", "b")
    assert s["n"] == 4
    assert s["median_ratio"] == 2.0  # ratios 1, 2, 2, 2
    assert s["ratio_q25"] == 1.75
    assert s["ratio_q75"] == 2.0
    # In units of log10(2), log a = 0,1,2,3 and log b = 0,0,1,2:
    # sum(dx*dy) = 3.5, sum(dx^2) = 5, sum(dy^2) = 2.75.
    assert s["pearson_log10"] == pytest.approx(3.5 / math.sqrt(5 * 2.75))
    # Ranks: a = 1,2,3,4 and b = 1.5,1.5,3,4 (tie gets the average rank):
    # sum(dx*dy) = 4.5, sum(dx^2) = 5, sum(dy^2) = 4.5.
    assert s["spearman_log10"] == pytest.approx(4.5 / math.sqrt(5 * 4.5))


def test_correlation_needs_three_pairs():
    df = pd.DataFrame(
        {"a": [1.0, 2.0], "b": [1.0, 2.0]},
        index=pd.date_range("2020-01-01", periods=2, freq="h", tz="UTC"),
    )
    s = summarize(add_ratio_columns(df, "a", "b"), "a", "b")
    assert s["n"] == 2
    assert s["pearson_log10"] is None
    assert s["spearman_log10"] is None


def test_summary_groups_by_day_and_mode():
    index = pd.to_datetime(
        ["2020-01-01T10:00", "2020-01-01T11:00", "2020-01-02T10:00"], utc=True
    )
    df = pd.DataFrame(
        {"a": [2.0, 4.0, 3.0], "b": [1.0, 2.0, 3.0], "mode": ["LDL", "LDL", "SDL"]},
        index=index,
    )
    groups = summarize_groups(add_ratio_columns(df, "a", "b"), "a", "b")
    assert groups["overall"]["n"] == 3
    assert groups["by_day"]["2020-01-01"]["median_ratio"] == 2.0
    assert groups["by_day"]["2020-01-02"]["median_ratio"] == 1.0
    assert set(groups["by_mode"]) == {"LDL", "SDL"}


# --- Whole comparison ------------------------------------------------------

MIP_COLS = {"value": "N", "mode": "MODE"}
CC_COLS = {"value": "P"}


def times(start: str, n: int, step: str) -> pd.DataFrame:
    """An empty DataFrame with n UTC timestamps, to fill with .assign()."""
    return pd.DataFrame(index=pd.date_range(start, periods=n, freq=step, tz="UTC"))


def test_compare_datasets_end_to_end():
    # MIP: one point a minute for 30 min, 110; cross-cal: every 10 s, 100.
    mip = times("2020-01-01T10:00", 30, "1min").assign(N=110.0, MODE="LDL FULL")
    cc = times("2020-01-01T10:00", 180, "10s").assign(P=100.0)
    windows, _points, stats = compare_datasets(
        mip, cc, MIP_COLS, CC_COLS, "10min", 3, "30s"
    )
    assert list(windows.columns) == WINDOW_COLUMNS
    assert windows["ratio"].tolist() == [1.1, 1.1, 1.1]
    assert windows["mode"].tolist() == ["LDL", "LDL", "LDL"]
    assert stats["alignment"]["points"] == {
        "mip_points": 30,
        "matched": 30,
        "unmatched": 0,
    }
    assert stats["windows"]["overall"]["median_ratio"] == 1.1
    assert stats["points"]["by_mode"]["LDL"]["n"] == 30
    assert "not independent" in stats["caveat"]


def test_compare_datasets_without_overlap_returns_empty_results():
    mip = times("2020-01-01T10:00", 30, "1min").assign(N=110.0, MODE="LDL FULL")
    cc = times("2020-01-02T10:00", 180, "10s").assign(P=100.0)
    windows, points, stats = compare_datasets(
        mip, cc, MIP_COLS, CC_COLS, "10min", 3, "30s"
    )
    assert windows.empty
    assert stats["windows"]["overall"] == {"n": 0}
    assert stats["alignment"]["points"]["unmatched"] == 30
    assert len(points) == 30  # every MIP point is still listed
