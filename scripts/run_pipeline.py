"""Run the main pipeline once: read, clean, resample, plot, write provenance.

Usage (from the repository root, after scripts.download):
    python -m scripts.run_pipeline [--config config.yaml]

Reads the MIP files listed in the ``pipeline`` section of config.yaml. Each
run writes to its own folder outputs/<run_id>/ so earlier results are never
overwritten:
    density.png            the plot
    density_resampled.csv  mean, std, count per window
    provenance.json        inputs + checksums, parameters, cleaning report, code version
"""

import argparse
import logging
from pathlib import Path

import yaml

from mip.dataset import load_dataset
from mip.plot import plot_density
from mip.provenance import build_provenance, new_run_dir, write_provenance
from mip.reader import resolve_backend
from mip.resample import resample

logger = logging.getLogger("run_pipeline")

REPO_DIR = Path(__file__).resolve().parent.parent


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--config", type=Path, default=Path("config.yaml"))
    args = parser.parse_args()
    logging.basicConfig(
        level=logging.INFO, format="%(levelname)s %(name)s: %(message)s"
    )

    config = yaml.safe_load(args.config.read_text(encoding="utf-8"))
    run = config["pipeline"]
    window = run["resample_window"]
    sources_file = Path(run["sources"]["mip"])
    backend = resolve_backend(config["reader_backend"])  # after any fallback

    # 1. Read, check and clean every listed file. 2. Resample.
    mip = load_dataset(
        "mip",
        sources_file,
        Path(config["raw_dir"]),
        config["datasets"]["mip"]["columns"],
        backend,
    )
    value = mip.columns["value"]
    stats = resample(mip.data, value, window)

    # 3. Outputs, in a new folder per run.
    run_id, run_dir = new_run_dir(Path(config["output_dir"]))
    plot_path = plot_density(
        mip.data,
        stats,
        window,
        value,
        mip.unit,
        mip.dataset_id,
        run_dir / "density.png",
    )
    csv_path = run_dir / "density_resampled.csv"
    stats.to_csv(csv_path)

    # 4. Provenance last, so it can include the checksums of the outputs.
    record = build_provenance(
        run_id=run_id,
        datasets={"mip": mip.provenance_entry(sources_file)},
        parameters={
            "config_file": str(args.config),
            "reader_backend": backend,
            "resample_window": window,
        },
        outputs=[plot_path, csv_path],
        repo_dir=REPO_DIR,
    )
    write_provenance(record, run_dir / "provenance.json")
    logger.info("run %s written to %s", run_id, run_dir)


if __name__ == "__main__":
    main()
