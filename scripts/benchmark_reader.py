"""Benchmark the table readers on a large synthetic file in the MIP format.

Usage (from the repository root, after `pip install -e .`):
    python -m scripts.benchmark_reader [--rows 1000000] [--repeat 5] [--dir DIR]

Writes a synthetic label and table to a temporary folder (or DIR): the column
layout of MIP_DENSITY.FMT (11 columns, 128-byte rows, see docs/DATA_NOTES.md
section 4) filled with random values. Then times each reader from the file to
a DataFrame indexed by UTC time:

  * the Python reader (mip.reader, backend "python");
  * pandas.read_fwf, with the column positions taken from the label. It makes
    none of our checks (file size, CR LF, ASCII, strict time format);
  * the C++ reader (backend "cpp");
  * for information, the C++ parse alone (mip._fastreader.parse_table on the
    bytes in memory, no DataFrame), to show where the rest of the time goes.

After one untimed run of each (a warm-up, and a check that it returns exactly
the Python reader's DataFrame), each reader runs --repeat times, interleaved,
and the table gives the median.
"""

import argparse
import logging
import platform
import statistics
import tempfile
import time
from collections.abc import Callable
from pathlib import Path

import numpy as np
import pandas as pd

from mip import reader
from mip.label import read_label
from mip.reader import TIME_FORMAT, read_table

logger = logging.getLogger("benchmark_reader")

# Column layout of MIP_DENSITY.FMT: name, DATA_TYPE, START_BYTE, BYTES.
# Text values sit between quotes, which START_BYTE leaves out.
MIP_LAYOUT = [
    ("ELECTRON_DENSITY_UTC_TIME", "TIME", 1, 23),
    ("DELTA_TIME", "ASCII_REAL", 25, 5),
    ("ELECTRON_DENSITY", "ASCII_REAL", 31, 9),
    ("UNCERTAINTY_ELECTRON_DENSITY", "ASCII_REAL", 41, 9),
    ("QUALITY_SNR", "ASCII_REAL", 51, 4),
    ("QUALITY_SPECTRUM", "ASCII_REAL", 56, 4),
    ("DETECTION_RATE", "ASCII_REAL", 61, 4),
    ("SPECTRUM_UTC_TIME", "TIME", 66, 23),
    ("INSTRUMENT_MODE", "CHARACTER", 91, 14),
    ("TRANSMISSION_LEVEL", "CHARACTER", 108, 4),
    ("TMRATE", "CHARACTER", 115, 11),
]
ROW_BYTES = 128
TIME_COLUMN = "ELECTRON_DENSITY_UTC_TIME"


# --- Synthetic data --------------------------------------------------------


def write_synthetic(directory: Path, rows: int, seed: int = 0) -> Path:
    """Write SYNTHETIC.LBL and SYNTHETIC.TAB, return the label path.

    The values are random, only their layout matters: times every 20 s from
    2014-11-01, densities from 10 to 10,000, quality indexes from 0 to 1,
    and mode strings that occur in the real files.
    """
    rng = np.random.default_rng(seed)
    start = np.datetime64("2014-11-01T00:00:00.000")
    t = start + np.arange(rows) * np.timedelta64(20_000, "ms")
    times = np.datetime_as_string(t, unit="ms")  # 2014-11-01T00:00:20.000
    spectrum_times = np.datetime_as_string(t - np.timedelta64(3_010, "ms"), unit="ms")
    density = 10 ** rng.uniform(1, 4, rows)
    uncertainty = density * rng.uniform(0.05, 0.3, rows)
    quality = rng.uniform(0, 1, (rows, 3))
    modes = ["LDL FULL", "LDL WINDOW", "SDL_AntiPhased"]
    mode = rng.choice(modes, rows, p=[0.98, 0.015, 0.005])
    rate = rng.choice(["Normal rate", "Burst rate"], rows, p=[0.99, 0.01])

    lines = [
        f"{times[i]} 3.010 {density[i]:9.2f} {uncertainty[i]:9.2f} "
        f"{quality[i, 0]:4.2f} {quality[i, 1]:4.2f} {quality[i, 2]:4.2f} "
        f'{spectrum_times[i]} "{mode[i]:<14}" "1/2 " "{rate[i]:<11}"\r\n'
        for i in range(rows)
    ]
    tab = directory / "SYNTHETIC.TAB"
    tab.write_bytes("".join(lines).encode("ascii"))

    columns = "".join(
        f" OBJECT = COLUMN\n  NAME = {name}\n  DATA_TYPE = {data_type}\n"
        f"  START_BYTE = {start_byte}\n  BYTES = {size}\n END_OBJECT = COLUMN\n"
        for name, data_type, start_byte, size in MIP_LAYOUT
    )
    label = directory / "SYNTHETIC.LBL"
    label.write_text(
        "PDS_VERSION_ID = PDS3\n"
        "RECORD_TYPE = FIXED_LENGTH\n"
        f"RECORD_BYTES = {ROW_BYTES}\n"
        f"FILE_RECORDS = {rows}\n"
        '^TABLE = ("SYNTHETIC.TAB", 1)\n'
        'DATA_SET_ID = "SYNTHETIC-BENCHMARK"\n'
        "OBJECT = TABLE\n"
        " INTERCHANGE_FORMAT = ASCII\n"
        f" ROWS = {rows}\n"
        f" COLUMNS = {len(MIP_LAYOUT)}\n"
        f" ROW_BYTES = {ROW_BYTES}\n"
        f"{columns}"
        "END_OBJECT = TABLE\n"
        "END\n",
        encoding="ascii",
    )
    return label


# --- Readers ---------------------------------------------------------------


def read_with_fwf(label_path: Path) -> pd.DataFrame:
    """pandas.read_fwf with the column positions and types from the label."""
    label = read_label(label_path)
    dtypes = {"ASCII_REAL": "float64", "ASCII_INTEGER": "int64"}
    df = pd.read_fwf(
        label.data_file,
        colspecs=[
            (c.start_byte - 1, c.start_byte - 1 + c.bytes) for c in label.columns
        ],
        names=[c.name for c in label.columns],
        dtype={c.name: dtypes.get(c.data_type, "str") for c in label.columns},
        header=None,
    )
    for c in label.columns:
        if c.data_type == "TIME":
            df[c.name] = pd.to_datetime(df[c.name], format=TIME_FORMAT, utc=True)
    return df.set_index(TIME_COLUMN)


def python_reader(label_path: Path) -> pd.DataFrame:
    return read_table(label_path, TIME_COLUMN, "python")[0]


def cpp_reader(label_path: Path) -> pd.DataFrame:
    return read_table(label_path, TIME_COLUMN, "cpp")[0]


def cpp_parse_only(label_path: Path) -> dict:
    """Only mip._fastreader.parse_table: file bytes in, arrays and lists out."""
    label = read_label(label_path)
    data = memoryview(label.data_file.read_bytes())[label.data_offset :]
    specs = [(c.name, c.data_type, c.start_byte, c.bytes) for c in label.columns]
    return reader._fastreader.parse_table(
        data, label.rows, label.row_bytes, specs, label.data_file.name
    )


def compare_results(
    readers: dict[str, Callable[[Path], object]], label_path: Path
) -> dict[str, str]:
    """Run each reader once, untimed, and say whether it returns exactly the
    Python reader's DataFrame. Also a warm-up: the file is then in the cache."""
    expected = readers["Python reader"](label_path)
    same = {"Python reader": "yes"}
    for name, run in readers.items():
        if name != "Python reader":
            result = run(label_path)
            same[name] = same_as(result, expected)
            del result  # before the next reader runs
    return same


def same_as(result: object, expected: pd.DataFrame) -> str:
    if not isinstance(result, pd.DataFrame):
        return "n/a"
    try:
        pd.testing.assert_frame_equal(result, expected, check_exact=True)
    except AssertionError as error:
        return "no: " + str(error).splitlines()[0]
    return "yes"


def measure(
    readers: dict[str, Callable[[Path], object]], label_path: Path, repeat: int
) -> dict[str, list[float]]:
    """Wall-clock time of every run of every reader.

    The runs are interleaved (each reader once per round), so a slow-down of
    the machine, such as a hot CPU lowering its clock, affects all readers
    alike instead of whichever runs last. Each result is freed as soon as it
    is timed, so no reader runs short of memory because of another's result.
    """
    timings: dict[str, list[float]] = {name: [] for name in readers}
    for i in range(repeat):
        logger.info("round %d of %d", i + 1, repeat)
        for name, run in readers.items():
            start = time.perf_counter()
            result = run(label_path)
            timings[name].append(time.perf_counter() - start)
            del result  # freed after the timer stopped
    return timings


# --- Report ----------------------------------------------------------------


def cpu_name() -> str:
    try:
        for line in Path("/proc/cpuinfo").read_text().splitlines():
            if line.startswith("model name"):
                return line.split(":", 1)[1].strip()
    except OSError:
        pass
    return platform.processor() or "unknown CPU"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--rows", type=int, default=1_000_000)
    parser.add_argument("--repeat", type=int, default=5)
    parser.add_argument("--dir", type=Path, help="keep the synthetic files here")
    args = parser.parse_args()
    logging.basicConfig(
        level=logging.INFO, format="%(levelname)s %(name)s: %(message)s"
    )
    logging.getLogger("mip.reader").setLevel(logging.WARNING)  # one line per read

    with tempfile.TemporaryDirectory() as tmp:
        directory = args.dir or Path(tmp)
        directory.mkdir(parents=True, exist_ok=True)
        logger.info("writing %d synthetic rows to %s", args.rows, directory)
        label_path = write_synthetic(directory, args.rows)
        size_mb = read_label(label_path).data_file.stat().st_size / 1e6

        readers = {"Python reader": python_reader, "pandas.read_fwf": read_with_fwf}
        if reader._fastreader is not None:
            readers["C++ reader"] = cpp_reader
            readers["C++ parse only (no DataFrame)"] = cpp_parse_only
        else:
            logger.warning("C++ reader not built (pip install -e .): not timed")

        logger.info("checking results (one untimed run of each reader)")
        same = compare_results(readers, label_path)
        timings = measure(readers, label_path, args.repeat)

    reference = statistics.median(timings["Python reader"])
    print(
        f"\n{args.rows:,} rows, {size_mb:.0f} MB; median of {args.repeat} runs\n"
        f"{cpu_name()}, {platform.system()} {platform.release()}, "
        f"Python {platform.python_version()}, numpy {np.__version__}, "
        f"pandas {pd.__version__}\n"
    )
    print("| Reader | Median (s) | Fastest-slowest (s) | Speed-up | Same DataFrame |")
    print("|---|---:|---:|---:|---|")
    for name, times in timings.items():
        median = statistics.median(times)
        print(
            f"| {name} | {median:.2f} | {min(times):.2f}-{max(times):.2f} "
            f"| {reference / median:.1f}x | {same[name]} |"
        )


if __name__ == "__main__":
    main()
