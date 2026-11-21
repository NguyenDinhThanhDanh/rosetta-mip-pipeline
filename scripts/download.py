"""Download the archive files listed in the sources file into the raw data folder.

Usage (from the repository root):
    python -m scripts.download               # uses config.yaml
    python -m scripts.download --force       # re-download files already present

The sources file holds one URL per line; blank lines and lines starting
with '#' are ignored. Files already on disk are skipped unless --force is given.
"""

import argparse
import logging
from pathlib import Path
from urllib.parse import urlparse

import requests
import yaml

logger = logging.getLogger("download")

# Seconds to wait for the server before giving up on one file.
TIMEOUT_S = 60


def read_sources(path: Path) -> list[str]:
    """Return the URLs listed in the sources file, skipping comments and blanks."""
    urls = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            urls.append(line)
    return urls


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

    urls = read_sources(Path(config["sources_file"]))
    logger.info("%d files listed in %s", len(urls), config["sources_file"])
    for url in urls:
        download_file(url, raw_dir, force=args.force)


if __name__ == "__main__":
    main()
