"""Tests for mip.reader: loading a table and refusing files that do not match."""

import pandas as pd
import pytest

from mip.reader import ReaderError, read_table
from tests.conftest import FIXTURES


def test_index_is_utc_time():
    df, _ = read_table(FIXTURES / "tiny.lbl", "UTC_TIME")
    assert df.index.name == "UTC_TIME"
    assert str(df.index.tz) == "UTC"
    assert df.index[1] == pd.Timestamp("2020-01-01T00:00:10", tz="UTC")


def test_dtypes_follow_label():
    df, _ = read_table(FIXTURES / "tiny.lbl", "UTC_TIME")
    assert df["VALUE"].dtype == "float64"
    assert df["QUALITY"].dtype == "float64"
    assert pd.api.types.is_string_dtype(df["MODE"])


def test_values_read_as_written():
    df, _ = read_table(FIXTURES / "tiny.lbl", "UTC_TIME")
    # The reader does not replace missing constants: -999 is still there.
    assert df["VALUE"].tolist() == [12.5, -999.0, 30.0]
    assert df["MODE"].tolist() == ["LDL", "SDL", "LDL"]  # padding stripped


def test_returns_label():
    _, label = read_table(FIXTURES / "tiny.lbl", "UTC_TIME")
    assert label.keywords["DATA_SET_ID"] == "TEST-DATASET-V1.0"


def test_unknown_time_column_raises():
    with pytest.raises(ReaderError, match="no column named"):
        read_table(FIXTURES / "tiny.lbl", "NOT_A_COLUMN")


def test_non_time_index_column_raises():
    with pytest.raises(ReaderError, match="not a TIME column"):
        read_table(FIXTURES / "tiny.lbl", "VALUE")


# --- Files that do not match their label must fail loudly ------------------


def test_truncated_file_raises(fixture_copy):
    tab = fixture_copy / "tiny.tab"
    tab.write_bytes(tab.read_bytes()[:-45])  # drop the last row
    with pytest.raises(ReaderError, match="label announces 3 rows"):
        read_table(fixture_copy / "tiny.lbl", "UTC_TIME")


def test_missing_crlf_raises(fixture_copy):
    tab = fixture_copy / "tiny.tab"
    data = tab.read_bytes().replace(b"\r\n", b" \n")  # same size, no CR
    tab.write_bytes(data)
    with pytest.raises(ReaderError, match="row 1 does not end with CR LF"):
        read_table(fixture_copy / "tiny.lbl", "UTC_TIME")


def test_bad_number_reports_row_and_column(fixture_copy):
    tab = fixture_copy / "tiny.tab"
    tab.write_bytes(tab.read_bytes().replace(b"  30.00", b"  3x.00"))
    with pytest.raises(ReaderError, match="row 3, column VALUE"):
        read_table(fixture_copy / "tiny.lbl", "UTC_TIME")


def test_bad_time_raises(fixture_copy):
    tab = fixture_copy / "tiny.tab"
    tab.write_bytes(
        tab.read_bytes().replace(b"2020-01-01T00:00:10", b"2020-13-01T00:00:10")
    )
    with pytest.raises(ReaderError, match="row 2, column UTC_TIME"):
        read_table(fixture_copy / "tiny.lbl", "UTC_TIME")
