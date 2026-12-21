"""Tests for mip.reader: loading a table and refusing files that do not match.

Every test runs on both backends (the ``backend`` fixture in conftest.py).
"""

import pandas as pd
import pytest

from mip.reader import ReaderError, read_table
from tests.conftest import FIXTURES


def test_index_is_utc_time(backend):
    df, _ = read_table(FIXTURES / "tiny.lbl", "UTC_TIME", backend)
    assert df.index.name == "UTC_TIME"
    assert str(df.index.tz) == "UTC"
    assert df.index[1] == pd.Timestamp("2020-01-01T00:00:10", tz="UTC")


def test_dtypes_follow_label(backend):
    df, _ = read_table(FIXTURES / "tiny.lbl", "UTC_TIME", backend)
    assert df["VALUE"].dtype == "float64"
    assert df["QUALITY"].dtype == "float64"
    assert pd.api.types.is_string_dtype(df["MODE"])


def test_values_read_as_written(backend):
    df, _ = read_table(FIXTURES / "tiny.lbl", "UTC_TIME", backend)
    # The reader does not replace missing constants: -999 is still there.
    assert df["VALUE"].tolist() == [12.5, -999.0, 30.0]
    assert df["MODE"].tolist() == ["LDL", "SDL", "LDL"]  # padding stripped


def test_returns_label(backend):
    _, label = read_table(FIXTURES / "tiny.lbl", "UTC_TIME", backend)
    assert label.keywords["DATA_SET_ID"] == "TEST-DATASET-V1.0"


def test_unknown_time_column_raises(backend):
    with pytest.raises(ReaderError, match="no column named"):
        read_table(FIXTURES / "tiny.lbl", "NOT_A_COLUMN", backend)


def test_non_time_index_column_raises(backend):
    with pytest.raises(ReaderError, match="not a TIME column"):
        read_table(FIXTURES / "tiny.lbl", "VALUE", backend)


def test_unknown_backend_raises():
    with pytest.raises(ValueError, match="unknown reader backend 'fortran'"):
        read_table(FIXTURES / "tiny.lbl", "UTC_TIME", "fortran")


# --- Files that do not match their label must fail loudly ------------------


def corrupt(fixture_copy, old: bytes, new: bytes) -> None:
    """Replace bytes in the copied table (same length keeps the file size)."""
    tab = fixture_copy / "tiny.tab"
    tab.write_bytes(tab.read_bytes().replace(old, new))


def test_truncated_file_raises(fixture_copy, backend):
    tab = fixture_copy / "tiny.tab"
    tab.write_bytes(tab.read_bytes()[:-45])  # drop the last row
    with pytest.raises(ReaderError, match="label announces 3 rows"):
        read_table(fixture_copy / "tiny.lbl", "UTC_TIME", backend)


def test_missing_crlf_raises(fixture_copy, backend):
    corrupt(fixture_copy, b"\r\n", b" \n")  # same size, no CR
    with pytest.raises(ReaderError, match="row 1 does not end with CR LF"):
        read_table(fixture_copy / "tiny.lbl", "UTC_TIME", backend)


def test_non_ascii_byte_raises(fixture_copy, backend):
    corrupt(fixture_copy, b"SDL", b"SD\xc9")  # a Latin-1 E-acute, one byte
    with pytest.raises(ReaderError, match="row 2 contains a non-ASCII byte"):
        read_table(fixture_copy / "tiny.lbl", "UTC_TIME", backend)


def test_bad_number_reports_row_and_column(fixture_copy, backend):
    corrupt(fixture_copy, b"  30.00", b"  3x.00")
    with pytest.raises(ReaderError, match="row 3, column VALUE"):
        read_table(fixture_copy / "tiny.lbl", "UTC_TIME", backend)


def test_underscore_in_number_raises(fixture_copy, backend):
    # float("3_0.0") is 30.0 in Python, but PDS3 numbers have no underscores.
    corrupt(fixture_copy, b"  30.00", b"  3_0.0")
    with pytest.raises(ReaderError, match="row 3, column VALUE: cannot read '  3_0.0'"):
        read_table(fixture_copy / "tiny.lbl", "UTC_TIME", backend)


def test_bad_time_raises(fixture_copy, backend):
    corrupt(fixture_copy, b"2020-01-01T00:00:10", b"2020-13-01T00:00:10")
    with pytest.raises(ReaderError, match="row 2, column UTC_TIME"):
        read_table(fixture_copy / "tiny.lbl", "UTC_TIME", backend)


def test_time_parts_must_have_full_width(fixture_copy, backend):
    # strptime alone accepts a one-digit month; the products never write one.
    corrupt(fixture_copy, b"2020-01-01T00:00:10.000", b"2020-1-01T00:00:10.000 ")
    with pytest.raises(ReaderError, match="row 2, column UTC_TIME"):
        read_table(fixture_copy / "tiny.lbl", "UTC_TIME", backend)
