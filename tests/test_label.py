"""Tests for mip.label: PDS3 label parsing."""

from pathlib import Path

import pytest

from mip.label import LabelError, read_label
from tests.conftest import FIXTURES


def test_reads_table_info():
    label = read_label(FIXTURES / "tiny.lbl")
    assert label.table_name == "TEST_TABLE"
    assert label.rows == 3
    assert label.row_bytes == 45
    assert label.data_offset == 0  # ("TINY.TAB", 1 <BYTES>) -> byte 1 -> offset 0
    assert label.keywords["DATA_SET_ID"] == "TEST-DATASET-V1.0"  # quotes removed


def test_finds_data_file_ignoring_case():
    # The label says TINY.TAB, the file on disk is tiny.tab.
    label = read_label(FIXTURES / "tiny.lbl")
    assert label.data_file.name == "tiny.tab"


def test_reads_columns_names_types_positions_units():
    columns = read_label(FIXTURES / "tiny.lbl").columns
    assert [c.name for c in columns] == ["UTC_TIME", "VALUE", "QUALITY", "MODE"]
    assert [c.data_type for c in columns] == [
        "TIME",
        "ASCII_REAL",
        "ASCII_REAL",
        "CHARACTER",
    ]
    assert [(c.start_byte, c.bytes) for c in columns] == [
        (1, 23),
        (25, 7),
        (33, 4),
        (39, 4),
    ]
    assert [c.unit for c in columns] == [None, "CM^-3", "N/A", None]


def test_reads_missing_constant_as_text():
    columns = {c.name: c for c in read_label(FIXTURES / "tiny.lbl").columns}
    assert columns["VALUE"].missing_constant == "-999.00"
    assert columns["QUALITY"].missing_constant is None


def test_joins_multiline_description():
    time_col = read_label(FIXTURES / "tiny.lbl").columns[0]
    assert time_col.description == "UTC time of the measurement"


def test_set_spanning_two_lines_is_one_value():
    # INSTRUMENT_ID = {"RPCMIP",\n "RPCLAP"} in the fixture, kept as written.
    keywords = read_label(FIXTURES / "tiny.lbl").keywords
    assert keywords["INSTRUMENT_ID"].startswith('{"RPCMIP",')
    assert keywords["INSTRUMENT_ID"].endswith('"RPCLAP"}')


def test_unmatched_bracket_inside_text_is_ignored():
    mode = read_label(FIXTURES / "tiny.lbl").columns[3]
    assert mode.description.endswith("LDL, SDL)")


def test_structure_file_gives_same_columns_as_inline():
    inline = read_label(FIXTURES / "tiny.lbl")
    with_fmt = read_label(FIXTURES / "tiny_fmt.lbl")
    assert with_fmt.structure_file.name == "tiny.fmt"
    assert with_fmt.columns == inline.columns


# --- Malformed labels must fail loudly -------------------------------------


def write_label(folder: Path, text: str) -> Path:
    path = folder / "bad.lbl"
    path.write_text(text)
    return path


def tiny_label_text() -> str:
    return (FIXTURES / "tiny.lbl").read_text()


def test_unclosed_object_raises(fixture_copy):
    text = tiny_label_text().replace("END_OBJECT        = TEST_TABLE\n", "")
    with pytest.raises(LabelError, match="never closed"):
        read_label(write_label(fixture_copy, text))


def test_unclosed_quote_raises(fixture_copy):
    text = 'PDS_VERSION_ID = PDS3\nNOTE = "this string never ends\nROWS = 3\n'
    with pytest.raises(LabelError, match="never closed"):
        read_label(write_label(fixture_copy, text))


def test_unclosed_set_raises(fixture_copy):
    text = 'PDS_VERSION_ID = PDS3\nIDS = {"A", "B",\nROWS = 3\n'
    with pytest.raises(LabelError, match="never closed"):
        read_label(write_label(fixture_copy, text))


def test_unclosed_quote_in_middle_still_fails(fixture_copy):
    # The open quote swallows lines up to the next quote in the file;
    # the parser then sees a broken statement and must still refuse the label.
    text = tiny_label_text().replace('"TEST-DATASET-V1.0"', '"TEST-DATASET-V1.0')
    with pytest.raises(LabelError):
        read_label(write_label(fixture_copy, text))


def test_column_count_mismatch_raises(fixture_copy):
    text = tiny_label_text().replace("COLUMNS          = 4", "COLUMNS          = 5")
    with pytest.raises(LabelError, match="announces 5 columns"):
        read_label(write_label(fixture_copy, text))


def test_overlapping_columns_raise(fixture_copy):
    # Make QUALITY start inside VALUE (bytes 25-31).
    text = tiny_label_text().replace("START_BYTE       = 33", "START_BYTE       = 30")
    with pytest.raises(LabelError, match="overlap"):
        read_label(write_label(fixture_copy, text))


def test_column_beyond_row_raises(fixture_copy):
    # Move MODE (4 bytes) to start at byte 44: it would end at 47 > ROW_BYTES 45.
    text = tiny_label_text().replace("START_BYTE       = 39", "START_BYTE       = 44")
    with pytest.raises(LabelError, match="beyond ROW_BYTES"):
        read_label(write_label(fixture_copy, text))


def test_missing_data_file_raises(fixture_copy):
    (fixture_copy / "tiny.tab").unlink()
    with pytest.raises(FileNotFoundError, match="TINY.TAB"):
        read_label(fixture_copy / "tiny.lbl")
