"""Tests for mip.dataset: sources lists and loading a whole dataset."""

import shutil

import pytest

from mip.dataset import label_paths, load_dataset, read_sources
from tests.conftest import FIXTURES

COLUMNS = {"time": "UTC_TIME", "value": "VALUE", "quality": ["QUALITY"]}


def write_sources(folder, *names):
    path = folder / "sources.txt"
    lines = ["# comment line", ""] + [f"https://example.org/data/{n}" for n in names]
    path.write_text("\n".join(lines) + "\n")
    return path


def test_read_sources_skips_comments_and_blanks(tmp_path):
    path = write_sources(tmp_path, "a.lbl", "a.tab")
    assert read_sources(path) == [
        "https://example.org/data/a.lbl",
        "https://example.org/data/a.tab",
    ]


def test_label_paths_keeps_only_labels_in_order(tmp_path):
    path = write_sources(tmp_path, "b.lbl", "b.tab", "a.LBL", "x.fmt")
    assert [p.name for p in label_paths(path, tmp_path)] == ["b.lbl", "a.LBL"]


def test_load_dataset_reads_and_cleans(tmp_path):
    sources = write_sources(tmp_path, "tiny.lbl", "tiny.tab")
    ds = load_dataset("test", sources, FIXTURES, COLUMNS)
    assert ds.dataset_id == "TEST-DATASET-V1.0"
    assert ds.unit == "CM^-3"
    # Same cleaning as the main run: missing constant removed, QUALITY 1.5 flagged.
    assert ds.cleaning_report["rows_in"] == 3
    assert ds.cleaning_report["rows_out"] == 2
    assert ds.cleaning_report["flagged"]["quality_out_of_range"] == 1
    assert [p.name for p in ds.input_files()] == ["tiny.lbl", "tiny.tab"]


def test_two_files_are_stacked(tmp_path, fixture_copy):
    # A second copy of the fixture, one day later, listed after the first.
    second = fixture_copy / "tiny2.lbl"
    second.write_text(
        (FIXTURES / "tiny.lbl").read_text().replace("TINY.TAB", "TINY2.TAB")
    )
    tab = (FIXTURES / "tiny.tab").read_bytes().replace(b"2020-01-01", b"2020-01-02")
    (fixture_copy / "tiny2.tab").write_bytes(tab)
    sources = write_sources(tmp_path, "tiny.lbl", "tiny.tab", "tiny2.lbl", "tiny2.tab")

    ds = load_dataset("test", sources, fixture_copy, COLUMNS)
    assert ds.cleaning_report["rows_in"] == 6
    assert len(ds.labels) == 2
    assert ds.data.index.is_monotonic_increasing


def test_files_from_different_datasets_are_refused(tmp_path, fixture_copy):
    other = fixture_copy / "other.lbl"
    text = (FIXTURES / "tiny.lbl").read_text()
    other.write_text(text.replace("TEST-DATASET-V1.0", "OTHER-DATASET-V1.0"))
    shutil.copy(FIXTURES / "tiny.tab", fixture_copy / "tiny.tab")
    sources = write_sources(tmp_path, "tiny.lbl", "other.lbl")
    with pytest.raises(ValueError, match="different DATA_SET_ID"):
        load_dataset("test", sources, fixture_copy, COLUMNS)


def test_empty_sources_file_is_refused(tmp_path):
    sources = write_sources(tmp_path)
    with pytest.raises(ValueError, match="no .LBL file"):
        load_dataset("test", sources, FIXTURES, COLUMNS)
