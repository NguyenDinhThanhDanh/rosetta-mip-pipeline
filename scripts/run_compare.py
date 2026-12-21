"""Comparison run: MIP electron density vs cross-calibrated MIP/LAP density.

Usage (from the repository root, after scripts.download):
    python -m scripts.run_compare [--config config.yaml]

Reads the two sources files of the ``compare`` section of config.yaml and
applies the same reading checks and cleaning rules to both datasets, then
compares them (mip.compare). Each run writes to its own folder
outputs/<run_id>/:
    comparison.csv              one row per compared window
    comparison_stats.json       alignment counts and summaries (overall, per day, per mode)
    comparison_timeseries.png   both series over time
    comparison_ratio.png        ratio MIP / cross-cal over time
    comparison_scatter.png      MIP vs cross-cal, log-log
    provenance.json             both datasets (inputs, checksums, cleaning), parameters
"""

import argparse
import json
import logging
from pathlib import Path

import yaml

from mip.compare import compare_datasets
from mip.dataset import load_dataset
from mip.plot import (
    plot_comparison_ratio,
    plot_comparison_scatter,
    plot_comparison_timeseries,
)
from mip.provenance import build_provenance, new_run_dir, write_provenance
from mip.reader import resolve_backend

logger = logging.getLogger("run_compare")

REPO_DIR = Path(__file__).resolve().parent.parent


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--config", type=Path, default=Path("config.yaml"))
    args = parser.parse_args()
    logging.basicConfig(
        level=logging.INFO, format="%(levelname)s %(name)s: %(message)s"
    )

    config = yaml.safe_load(args.config.read_text(encoding="utf-8"))
    run = config["compare"]
    raw_dir = Path(config["raw_dir"])
    backend = resolve_backend(config["reader_backend"])  # after any fallback

    # 1. Load and clean both datasets with the same rules.
    datasets = {
        name: load_dataset(
            name, Path(sources), raw_dir, config["datasets"][name]["columns"], backend
        )
        for name, sources in run["sources"].items()
    }
    mip, cc = datasets["mip"], datasets["crosscal"]

    # 2. Align and compute the metrics.
    windows, points, stats = compare_datasets(
        mip.data,
        cc.data,
        mip.columns,
        cc.columns,
        run["window"],
        run["min_count"],
        run["match_tolerance"],
    )
    stats["units"] = {"mean": mip.unit, "difference": mip.unit, "ratio": "N/A"}
    logger.info(
        "compared %d windows and %d matched points",
        stats["alignment"]["windows"]["windows_compared"],
        stats["alignment"]["points"]["matched"],
    )

    # 3. Outputs, in a new folder per run.
    run_id, run_dir = new_run_dir(Path(config["output_dir"]))
    csv_path = run_dir / "comparison.csv"
    windows.to_csv(csv_path)
    json_path = run_dir / "comparison_stats.json"
    json_path.write_text(json.dumps(stats, indent=2) + "\n", encoding="utf-8")
    plots = [
        plot_comparison_timeseries(
            mip.data[mip.columns["value"]],
            cc.data[cc.columns["value"]],
            mip.unit,
            run_dir / "comparison_timeseries.png",
        ),
        plot_comparison_ratio(
            windows, points, run["window"], run_dir / "comparison_ratio.png"
        ),
        plot_comparison_scatter(
            windows, points, mip.unit, run_dir / "comparison_scatter.png"
        ),
    ]

    # 4. Provenance last, so it can include the checksums of the outputs.
    record = build_provenance(
        run_id=run_id,
        datasets={
            name: ds.provenance_entry(Path(run["sources"][name]))
            for name, ds in datasets.items()
        },
        parameters={
            "config_file": str(args.config),
            "reader_backend": backend,
            "window": run["window"],
            "min_count": run["min_count"],
            "match_tolerance": run["match_tolerance"],
        },
        outputs=[csv_path, json_path, *plots],
        repo_dir=REPO_DIR,
    )
    write_provenance(record, run_dir / "provenance.json")
    logger.info("run %s written to %s", run_id, run_dir)


if __name__ == "__main__":
    main()
