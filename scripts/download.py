"""Download the archive files listed in the sources files into the raw data folder.

Usage (from the repository root):
    python -m scripts.download               # uses config.yaml
    python -m scripts.download --force       # re-download files already present

Downloads every sources file named in config.yaml (the main run and the
comparison run). A sources file holds one URL per line; blank lines and
lines starting with '#' are ignored. Files already on disk are skipped
unless --force is given.
"""

import argparse
import logging
from pathlib import Path
from urllib.parse import urlparse

import requests
import yaml

from mip.dataset import read_sources

logger = logging.getLogger("download")

# Seconds to wait for the server before giving up on one file.
TIMEOUT_S = 60


def sources_files(config: dict) -> list[Path]:
    """Every sources file named in the run sections of config.yaml, in order."""
    files: list[Path] = []
    for run in ("pipeline", "compare"):
        for path in config.get(run, {}).get("sources", {}).values():
            if Path(path) not in files:
                files.append(Path(path))
    return files


def download_file(url: str, dest_dir: Path, force: bool = False) -> Path:
    """Download one URL into dest_dir and return the local path.

    The file is first written as '<name>.part' and renamed only once complete,
    so an interrupted download never leaves a truncated file that looks valid.
    """
    name = Path(urlparse(url).path).name
    dest = dest_dir / name
    if dest.exists() and not force:
        logger.info("skip (already present): %s", name)
        return dest

    response = requests.get(url, timeout=TIMEOUT_S)
    response.raise_for_status()  # an HTTP error (404, 500...) stops the script

    tmp = dest.with_name(name + ".part")
    tmp.write_bytes(response.content)
    tmp.replace(dest)
    logger.info("downloaded %s (%d bytes)", name, len(response.content))
    return dest


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--config", type=Path, default=Path("config.yaml"))
    parser.add_argument(
        "--force", action="store_true", help="re-download existing files"
    )
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO, format="%(levelname)s %(name)s: %(message)s"
    )

    config = yaml.safe_load(args.config.read_text(encoding="utf-8"))
    raw_dir = Path(config["raw_dir"])
    raw_dir.mkdir(parents=True, exist_ok=True)

    for sources in sources_files(config):
        urls = read_sources(sources)
        logger.info("%d files listed in %s", len(urls), sources)
        for url in urls:
            download_file(url, raw_dir, force=args.force)


if __name__ == "__main__":
    main()
