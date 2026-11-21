"""Tests for mip.provenance: checksums and the record content."""

import json

from mip.provenance import build_provenance, git_state, sha256_file, write_provenance


def test_sha256_known_value(tmp_path):
    path = tmp_path / "abc.txt"
    path.write_bytes(b"abc")
    # Standard SHA-256 test vector for "abc".
    expected = "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
    assert sha256_file(path) == expected


def test_git_state_unknown_outside_a_repository(tmp_path):
    assert git_state(tmp_path) == {"commit": "unknown", "uncommitted_changes": None}


def test_record_contains_inputs_parameters_report_outputs(tmp_path):
    data = tmp_path / "in.tab"
    data.write_bytes(b"abc")
    plot = tmp_path / "out.png"
    plot.write_bytes(b"png")
    report = {"rows_in": 3, "removed": {}, "rows_out": 3}

    record = build_provenance(
        run_id="RUN",
        dataset_id="TEST-DATASET-V1.0",
        inputs=[data],
        parameters={"resample_window": "10min"},
        cleaning_report=report,
        outputs=[plot],
        repo_dir=tmp_path,
    )
    path = write_provenance(record, tmp_path / "provenance.json")
    loaded = json.loads(path.read_text())  # must be valid JSON

    assert loaded["dataset_id"] == "TEST-DATASET-V1.0"
    assert loaded["inputs"] == [
        {"file": "in.tab", "bytes": 3, "sha256": sha256_file(data)}
    ]
    assert loaded["parameters"] == {"resample_window": "10min"}
    assert loaded["cleaning_report"] == report
    assert loaded["outputs"][0]["file"] == "out.png"
    assert set(loaded["environment"]["packages"]) == {"numpy", "pandas", "matplotlib"}
