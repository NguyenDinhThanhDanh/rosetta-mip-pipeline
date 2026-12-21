"""The benchmark must time readers on a valid file and compare like with like."""

import pandas as pd

from mip.reader import read_table
from scripts.benchmark_reader import TIME_COLUMN, read_with_fwf, write_synthetic


def test_synthetic_file_is_valid_for_the_reader(tmp_path, backend):
    label_path = write_synthetic(tmp_path, rows=50)
    df, label = read_table(label_path, TIME_COLUMN, backend)
    assert len(df) == 50
    assert label.row_bytes == 128
    assert df.index.is_monotonic_increasing
    assert set(df["INSTRUMENT_MODE"]) <= {"LDL FULL", "LDL WINDOW", "SDL_AntiPhased"}


def test_read_fwf_returns_the_same_dataframe(tmp_path):
    label_path = write_synthetic(tmp_path, rows=50)
    expected, _ = read_table(label_path, TIME_COLUMN, "python")
    pd.testing.assert_frame_equal(read_with_fwf(label_path), expected, check_exact=True)
