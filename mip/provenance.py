"""Provenance record: everything needed to know how an output was produced.

Each run writes ``provenance.json`` next to its outputs with:
  - when it ran, and which code (git commit, plus whether the working tree
    had uncommitted changes) and library versions produced it
  - the dataset ID, and every input file with its size and SHA-256 checksum
  - the parameters used (window, column names)
  - the cleaning report (rows in, removed per rule, flagged, rows out)
  - every output file with its SHA-256 checksum

With this file, anyone can check that they have the same inputs (checksums)
and re-run the same code (commit) with the same parameters.
"""

import hashlib
import json
import platform
import subprocess
from datetime import UTC, datetime
from importlib.metadata import version
from pathlib import Path

# Libraries whose version can change the numbers or the plot.
TRACKED_PACKAGES = ["numpy", "pandas", "matplotlib"]


def sha256_file(path: Path) -> str:
    """SHA-256 checksum of a file, read in chunks so large files are fine."""
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def describe_file(path: Path) -> dict:
    """File name, size and checksum."""
    path = Path(path)
    return {
        "file": path.name,
        "bytes": path.stat().st_size,
        "sha256": sha256_file(path),
    }


def git_state(repo_dir: Path) -> dict:
    """Current commit and whether there are uncommitted changes.

    Returns "unknown" if git is unavailable or the repository has no commit yet,
    rather than failing the run: the record then shows honestly that the code
    version could not be determined.
    """

    def git(*args: str) -> str:
        result = subprocess.run(
            ["git", *args], cwd=repo_dir, capture_output=True, text=True, check=True
        )
        return result.stdout.strip()

    try:
        commit = git("rev-parse", "HEAD")
        dirty = git("status", "--porcelain", "--untracked-files=no") != ""
    except (OSError, subprocess.CalledProcessError):
        return {"commit": "unknown", "uncommitted_changes": None}
    return {"commit": commit, "uncommitted_changes": dirty}


def build_provenance(
    run_id: str,
    dataset_id: str,
    inputs: list[Path],
    parameters: dict,
    cleaning_report: dict,
    outputs: list[Path],
    repo_dir: Path,
) -> dict:
    """Assemble the provenance record as a JSON-serialisable dict."""
    return {
        "run_id": run_id,
        "created_utc": datetime.now(UTC).isoformat(timespec="seconds"),
        "code": git_state(repo_dir),
        "environment": {
            "python": platform.python_version(),
            "packages": {name: version(name) for name in TRACKED_PACKAGES},
        },
        "dataset_id": dataset_id,
        "inputs": [describe_file(p) for p in inputs],
        "parameters": parameters,
        "cleaning_report": cleaning_report,
        "outputs": [describe_file(p) for p in outputs],
    }


def write_provenance(record: dict, path: Path) -> Path:
    """Write the record as indented JSON and return its path."""
    path = Path(path)
    path.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    return path
