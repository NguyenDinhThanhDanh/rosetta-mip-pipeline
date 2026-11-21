"""Tests for mip.resample: window boundaries, gaps and counts."""

import math

import pandas as pd
import pytest

from mip.resample import resample


def frame(times: list[str], values: list[float]) -> pd.DataFrame:
    index = pd.to_datetime(times, utc=True, format="ISO8601")
    return pd.DataFrame({"N": values}, index=index)


def test_window_boundaries_are_left_closed():
    df = frame(
        ["2020-01-01T00:00:00", "2020-01-01T00:09:59.999", "2020-01-01T00:10:00"],
        [1.0, 3.0, 10.0],
    )
    stats = resample(df, "N", "10min")
    assert stats.index[0] == pd.Timestamp("2020-01-01T00:00", tz="UTC")
    assert stats["count"].tolist() == [2, 1]  # 00:10:00 opens the second window
    assert stats["mean"].tolist() == [2.0, 10.0]


def test_windows_aligned_on_midnight():
    df = frame(["2020-01-01T00:07:00", "2020-01-01T00:12:00"], [1.0, 2.0])
    stats = resample(df, "N", "10min")
    assert stats.index.tolist() == [
        pd.Timestamp("2020-01-01T00:00", tz="UTC"),
        pd.Timestamp("2020-01-01T00:10", tz="UTC"),
    ]


def test_gaps_are_not_filled():
    df = frame(["2020-01-01T00:00:00", "2020-01-01T00:35:00"], [1.0, 7.0])
    stats = resample(df, "N", "10min")
    assert stats["count"].tolist() == [1, 0, 0, 1]
    assert math.isnan(stats["mean"].iloc[1])  # no interpolation between 1 and 7
    assert math.isnan(stats["mean"].iloc[2])


def test_std_is_sample_std_and_nan_for_single_value():
    df = frame(
        ["2020-01-01T00:00:00", "2020-01-01T00:01:00", "2020-01-01T00:10:00"],
        [1.0, 3.0, 5.0],
    )
    stats = resample(df, "N", "10min")
    assert stats["std"].iloc[0] == pytest.approx(math.sqrt(2))  # ddof=1
    assert math.isnan(stats["std"].iloc[1])


def test_unsorted_input_raises():
    df = frame(["2020-01-01T00:05:00", "2020-01-01T00:00:00"], [1.0, 2.0])
    with pytest.raises(ValueError, match="sorted"):
        resample(df, "N", "10min")
