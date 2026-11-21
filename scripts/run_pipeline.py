"""Run the whole pipeline once: read, clean, resample, plot, write provenance.

Usage (from the repository root, after scripts.download):
    python -m scripts.run_pipeline [--config config.yaml]

Inputs are the .LBL files listed in the sources file (the .TAB and .FMT they
point to are found next to them in raw_dir). Each run writes to its own folder
outputs/<run_id>/ so earlier results are never overwritten:
    density.png          the plot
    density_resampled.csv  mean, std, count per window
    provenance.json      inputs + checksums, parameters, cleaning report, code version
"""

import argparse
import logging
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlparse

import pandas as pd
import yaml

from mip.clean import clean
from mip.label import TableLabel
from mip.plot import plot_density
from mip.provenance import build_provenance, write_provenance
from mip.reader import read_table
from mip.resample import resample
from scripts.download import read_sources

logger = logging.getLogger("run_pipeline")

REPO_DIR = Path(__file__).resolve().parent.parent


def label_paths(sources_file: Path, raw_dir: Path) -> list[Path]:
    """Local paths of the .LBL files listed in the sources file, in listed order."""
    names = [Path(urlparse(url).path).name for url in read_sources(sources_file)]
    return [raw_dir / name for name in names if name.lower().endswith(".lbl")]


def check_same_product_type(labels: list[TableLabel]) -> None:
    """All files must come from one dataset and share the same columns,
    otherwise concatenating them would mix incompatible data."""
    first = labels[0]
    for label in labels[1:]:
        if label.keywords.get("DATA_SET_ID") != first.keywords.get("DATA_SET_ID"):
            raise ValueError(f"{label.label_path.name}: different DATA_SET_ID")
        if label.columns != first.columns:
            raise ValueError(
                f"{label.label_path.name}: columns differ from the first file"
            )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--config", type=Path, default=Path("config.yaml"))
    args = parser.parse_args()
    logging.basicConfig(
        level=logging.INFO, format="%(levelname)s %(name)s: %(message)s"
    )

    config = yaml.safe_load(args.config.read_text(encoding="utf-8"))
    cols = config["columns"]
    window = config["resample_window"]

    # 1. Read every listed file and stack them in time.
    paths = label_paths(Path(config["sources_file"]), Path(config["raw_dir"]))
    if not paths:
        raise SystemExit("no .LBL file listed in the sources file")
    tables, labels = zip(*(read_table(p, cols["time"]) for p in paths), strict=True)
    check_same_product_type(list(labels))
    data = pd.concat(tables)

    # 2. Clean, 3. resample.
    columns = labels[0].columns
    cleaned, report = clean(
        data, columns, cols["value"], cols["uncertainty"], cols["quality"]
    )
    stats = resample(cleaned, cols["value"], window)

    # 4. Outputs, in a new folder per run (UTC time, sortable).
    run_id = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    run_dir = Path(config["output_dir"]) / run_id
    run_dir.mkdir(parents=True)  # fails if it already exists: never overwrite
    dataset_id = labels[0].keywords["DATA_SET_ID"]
    unit = next(c.unit for c in columns if c.name == cols["value"])

    plot_path = plot_density(
        cleaned, stats, window, cols["value"], unit, dataset_id, run_dir / "density.png"
    )
    csv_path = run_dir / "density_resampled.csv"
    stats.to_csv(csv_path)

    # 5. Provenance last, so it can include the checksums of the outputs.
    inputs: list[Path] = []
    for label in labels:
        inputs += [label.label_path, label.data_file]
    inputs += sorted({label.structure_file for label in labels if label.structure_file})
    record = build_provenance(
        run_id=run_id,
        dataset_id=dataset_id,
        inputs=inputs,
        parameters={
            "config_file": str(args.config),
            "resample_window": window,
            "columns": cols,
        },
        cleaning_report=report,
        outputs=[plot_path, csv_path],
        repo_dir=REPO_DIR,
    )
    write_provenance(record, run_dir / "provenance.json")
    logger.info("run %s written to %s", run_id, run_dir)


if __name__ == "__main__":
    main()
