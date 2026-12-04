"""Tests for mip.provenance: checksums, run folders and the record content."""

import json

from mip.provenance import (
    build_provenance,
    git_state,
    new_run_dir,
    sha256_file,
    write_provenance,
)


def test_sha256_known_value(tmp_path):
    path = tmp_path / "abc.txt"
    path.write_bytes(b"abc")
    # Standard SHA-256 test vector for "abc".
    expected = "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
    assert sha256_file(path) == expected


def test_git_state_unknown_outside_a_repository(tmp_path):
    assert git_state(tmp_path) == {"commit": "unknown", "uncommitted_changes": None}


def test_new_run_dir_creates_folder_named_by_run_id(tmp_path):
    run_id, run_dir = new_run_dir(tmp_path / "outputs")
    assert run_dir.is_dir()
    assert run_dir.name == run_id
    assert run_id.endswith("Z")  # UTC


def test_record_has_one_entry_per_dataset(tmp_path):
    mip_tab = tmp_path / "mip.tab"
    mip_tab.write_bytes(b"abc")
    cc_tab = tmp_path / "cc.tab"
    cc_tab.write_bytes(b"abcd")
    plot = tmp_path / "out.png"
    plot.write_bytes(b"png")
    report = {"rows_in": 3, "removed": {}, "rows_out": 3}

    record = build_provenance(
        run_id="RUN",
        datasets={
            "mip": {
                "dataset_id": "MIP-V1",
                "inputs": [mip_tab],
                "cleaning_report": report,
            },
            "crosscal": {
                "dataset_id": "CC-V1",
                "inputs": [cc_tab],
                "cleaning_report": report,
            },
        },
        parameters={"window": "10min", "min_count": 3},
        outputs=[plot],
        repo_dir=tmp_path,
    )
    path = write_provenance(record, tmp_path / "provenance.json")
    loaded = json.loads(path.read_text())  # must be valid JSON

    assert set(loaded["datasets"]) == {"mip", "crosscal"}
    assert loaded["datasets"]["mip"]["dataset_id"] == "MIP-V1"
    assert loaded["datasets"]["crosscal"]["inputs"] == [
        {"file": "cc.tab", "bytes": 4, "sha256": sha256_file(cc_tab)}
    ]
    assert loaded["datasets"]["mip"]["cleaning_report"] == report
    assert loaded["parameters"] == {"window": "10min", "min_count": 3}
    assert loaded["outputs"][0]["file"] == "out.png"
    assert set(loaded["environment"]["packages"]) == {"numpy", "pandas", "matplotlib"}
