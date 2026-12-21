"""Load one dataset from its sources list: read every file, check, stack, clean.

Shared by the main run (MIP only) and the comparison run (MIP and the
cross-calibrated MIP/LAP density), so both get exactly the same reading
checks and cleaning rules.
"""

from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

import pandas as pd

from mip.clean import clean
from mip.label import TableLabel
from mip.reader import read_table


@dataclass(frozen=True)
class Dataset:
    """A loaded and cleaned dataset, with what provenance needs to know."""

    name: str  # key in config.yaml, e.g. "mip" or "crosscal"
    dataset_id: str  # DATA_SET_ID from the labels
    labels: list[TableLabel]
    data: pd.DataFrame  # cleaned, indexed by UTC time
    cleaning_report: dict
    columns: dict  # the column names used (from config.yaml)
    unit: str  # unit of the value column, from the label

    def input_files(self) -> list[Path]:
        """Every file read: each .LBL and .TAB, then the .FMT file(s)."""
        files: list[Path] = []
        for label in self.labels:
            files += [label.label_path, label.data_file]
        files += sorted({lb.structure_file for lb in self.labels if lb.structure_file})
        return files

    def provenance_entry(self, sources_file: Path) -> dict:
        """The part of provenance.json describing this dataset."""
        return {
            "dataset_id": self.dataset_id,
            "sources_file": str(sources_file),
            "columns": self.columns,
            "inputs": self.input_files(),
            "cleaning_report": self.cleaning_report,
        }


def read_sources(path: Path) -> list[str]:
    """Return the URLs listed in a sources file, skipping comments and blanks."""
    urls = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            urls.append(line)
    return urls


def label_paths(sources_file: Path, raw_dir: Path) -> list[Path]:
    """Local paths of the .LBL files listed in a sources file, in listed order."""
    names = [Path(urlparse(url).path).name for url in read_sources(sources_file)]
    return [Path(raw_dir) / name for name in names if name.lower().endswith(".lbl")]


def check_same_product_type(labels: list[TableLabel]) -> None:
    """All files must come from one dataset and share the same columns,
    otherwise stacking them would mix incompatible data."""
    first = labels[0]
    for label in labels[1:]:
        if label.keywords.get("DATA_SET_ID") != first.keywords.get("DATA_SET_ID"):
            raise ValueError(f"{label.label_path.name}: different DATA_SET_ID")
        if label.columns != first.columns:
            raise ValueError(
                f"{label.label_path.name}: columns differ from the first file"
            )


def load_dataset(
    name: str, sources_file: Path, raw_dir: Path, columns: dict, backend: str = "python"
) -> Dataset:
    """Read every file listed in ``sources_file``, stack them and clean them.

    ``columns`` comes from config.yaml: time, value, uncertainty, quality.
    ``backend`` is the table reader: "python" or "cpp" (see mip.reader).
    """
    paths = label_paths(sources_file, raw_dir)
    if not paths:
        raise ValueError(f"no .LBL file listed in {sources_file}")

    tables, labels = zip(
        *(read_table(p, columns["time"], backend) for p in paths), strict=True
    )
    labels = list(labels)
    check_same_product_type(labels)

    label_columns = labels[0].columns
    cleaned, report = clean(
        pd.concat(tables),
        label_columns,
        columns["value"],
        columns.get("uncertainty"),
        columns.get("quality", []),
    )
    return Dataset(
        name=name,
        dataset_id=labels[0].keywords["DATA_SET_ID"],
        labels=labels,
        data=cleaned,
        cleaning_report=report,
        columns=columns,
        unit=next(c.unit for c in label_columns if c.name == columns["value"]),
    )
