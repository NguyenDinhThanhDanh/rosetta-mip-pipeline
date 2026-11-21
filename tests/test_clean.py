"""Tests for mip.clean: each rule on its own, then the full report."""

import pandas as pd

from mip.clean import (
    FLAG_COLUMN,
    clean,
    drop_conflicting_duplicates,
    drop_duplicate_rows,
    drop_impossible_values,
    drop_missing_values,
    flag_quality_out_of_range,
    replace_missing_constants,
    sort_by_time,
)
from mip.label import Column
from mip.reader import read_table
from tests.conftest import FIXTURES


def frame(seconds: list[int], values: list[float], **extra: list) -> pd.DataFrame:
    """Small DataFrame indexed by UTC times at the given seconds after 2020-01-01."""
    index = pd.Timestamp("2020-01-01", tz="UTC") + pd.to_timedelta(seconds, unit="s")
    return pd.DataFrame({"N": values, **extra}, index=index)


def test_replace_missing_constants():
    df = frame([0, 1, 2], [1.0, -999.0, 3.0])
    columns = [Column("N", "ASCII_REAL", 1, 7, missing_constant="-999.00")]
    out, replaced = replace_missing_constants(df, columns)
    assert replaced == {"N": 1}
    assert out["N"].isna().tolist() == [False, True, False]
    assert df["N"].tolist() == [1.0, -999.0, 3.0]  # input not modified


def test_column_without_missing_constant_untouched():
    df = frame([0], [-999.0])
    out, replaced = replace_missing_constants(df, [Column("N", "ASCII_REAL", 1, 7)])
    assert replaced == {}
    assert out["N"].tolist() == [-999.0]


def test_drop_missing_values():
    out, n = drop_missing_values(frame([0, 1], [float("nan"), 2.0]), "N")
    assert n == 1
    assert out["N"].tolist() == [2.0]


def test_drop_duplicate_rows_keeps_one_copy():
    df = frame([0, 0, 1], [5.0, 5.0, 6.0])
    out, n = drop_duplicate_rows(df)
    assert n == 1
    assert out["N"].tolist() == [5.0, 6.0]


def test_same_values_at_different_times_are_not_duplicates():
    out, n = drop_duplicate_rows(frame([0, 1], [5.0, 5.0]))
    assert n == 0
    assert len(out) == 2


def test_conflicting_duplicates_all_removed():
    df = frame([0, 1, 1, 2], [1.0, 2.0, 2.5, 3.0])
    out, n = drop_conflicting_duplicates(df)
    assert n == 2
    assert out["N"].tolist() == [1.0, 3.0]


def test_sort_by_time_counts_steps_back():
    df = frame([2, 0, 1], [3.0, 1.0, 2.0])
    out, n = sort_by_time(df)
    assert n == 1  # only 2 -> 0 goes backwards; 0 -> 1 is forward
    assert out["N"].tolist() == [1.0, 2.0, 3.0]


def test_drop_impossible_values():
    df = frame([0, 1, 2, 3], [10.0, 0.0, -1.0, 20.0], U=[1.0, 1.0, 1.0, -0.5])
    out, n = drop_impossible_values(df, "N", "U")
    assert n == 3  # zero density, negative density, negative uncertainty
    assert out["N"].tolist() == [10.0]


def test_flag_quality_out_of_range_keeps_rows():
    df = frame([0, 1, 2, 3], [1.0, 2.0, 3.0, 4.0], Q=[0.0, 1.0, 1.2, -0.1])
    out, n = flag_quality_out_of_range(df, ["Q"])
    assert n == 2
    assert len(out) == 4  # flagged, not removed
    assert out[FLAG_COLUMN].tolist() == [False, False, True, True]


def test_clean_report_on_fixture():
    # Fixture: row 2 has the missing constant, row 3 has QUALITY = 1.50.
    df, label = read_table(FIXTURES / "tiny.lbl", "UTC_TIME")
    out, report = clean(df, label.columns, "VALUE", quality_columns=["QUALITY"])
    assert report["rows_in"] == 3
    assert report["missing_constants_replaced"] == {"VALUE": 1}
    assert report["removed"]["missing_value"] == 1
    assert report["flagged"]["quality_out_of_range"] == 1
    assert report["rows_out"] == 2
    assert out["VALUE"].tolist() == [12.5, 30.0]


def test_clean_report_adds_up_with_every_rule():
    df = frame(
        [3, 1, 1, 2, 2, 4, 5],
        [10.0, 20.0, 20.0, 30.0, 31.0, -999.0, -5.0],
        Q=[0.5, 1.2, 1.2, 0.5, 0.5, 0.5, 0.5],
    )
    columns = [Column("N", "ASCII_REAL", 1, 7, missing_constant="-999.0")]
    out, report = clean(df, columns, "N", quality_columns=["Q"])
    assert report["removed"] == {
        "missing_value": 1,  # -999
        "duplicate_row": 1,  # second copy at t=1
        "conflicting_duplicate": 2,  # 30 and 31 at t=2
        "impossible_value": 1,  # -5
    }
    assert report["out_of_order_detected"] == 1  # t=3 then t=1
    assert report["flagged"]["quality_out_of_range"] == 1  # Q=1.2
    assert report["rows_out"] == report["rows_in"] - sum(report["removed"].values())
    assert out.index.is_monotonic_increasing
