"""Load a fixed-width PDS3 ASCII table into a pandas DataFrame, using its label.

The reader trusts nothing: before converting any value it checks that the
data file has exactly the size the label announces, that every row ends with
CR LF, and that the table is pure ASCII. Any value that cannot be converted to
its declared type raises ``ReaderError`` naming the file, the row and the
column.

Two backends do this work, with the same checks in the same order, the same
result and the same error messages (tests/test_fastreader.py compares them):

  * "python": the reference, a plain loop over rows and columns;
  * "cpp": the C++ extension ``mip._fastreader`` (src/fastreader.cpp), built
    by ``pip install -e .``. If it is not built, the Python backend runs
    instead and a warning is logged.

The reader only converts types. It does not sort, deduplicate or replace
missing constants: those are cleaning rules (see ``mip.clean``), and are
counted in the cleaning report.
"""

import logging
import re
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pandas as pd

from mip.label import Column, TableLabel, read_label

try:
    from mip import _fastreader
except ImportError:  # extension not built: only the Python backend is available
    _fastreader = None

logger = logging.getLogger(__name__)

BACKENDS = ("python", "cpp")
DATA_TYPES = ("ASCII_REAL", "ASCII_INTEGER", "TIME", "CHARACTER")

# PDS3 TIME values in these products look like 2014-11-09T04:05:57.309.
TIME_FORMAT = "%Y-%m-%dT%H:%M:%S.%f"
# strptime alone would also accept "2014-1-9t4:5:7.3". The products write
# every part at full width, so anything else is refused.
TIME_PATTERN = re.compile(
    r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}\.[0-9]{1,6}"
)

INT64_MIN, INT64_MAX = -(2**63), 2**63 - 1


class ReaderError(ValueError):
    """The data file does not match its label."""


def resolve_backend(backend: str) -> str:
    """The backend that will run: "cpp" becomes "python" if not built (warning)."""
    if backend not in BACKENDS:
        raise ValueError(
            f"unknown reader backend {backend!r}, expected one of {BACKENDS}"
        )
    if backend == "cpp" and _fastreader is None:
        logger.warning(
            "C++ reader not built (pip install -e .): using the Python reader"
        )
        return "python"
    return backend


# --- Checks shared by both backends ----------------------------------------


def _check_label(label: TableLabel, time_column: str) -> None:
    """Fail if the label describes a table this reader cannot read."""
    columns_by_name = {c.name: c for c in label.columns}
    if time_column not in columns_by_name:
        raise ReaderError(f"{label.label_path.name}: no column named {time_column}")
    if columns_by_name[time_column].data_type != "TIME":
        raise ReaderError(f"{time_column} is not a TIME column")
    if label.keywords.get("RECORD_TYPE") != "FIXED_LENGTH":
        raise ReaderError(
            f"{label.label_path.name}: only FIXED_LENGTH records are supported"
        )
    if label.table_keywords.get("INTERCHANGE_FORMAT") != "ASCII":
        raise ReaderError(f"{label.label_path.name}: only ASCII tables are supported")
    for col in label.columns:
        if col.data_type not in DATA_TYPES:
            raise ReaderError(
                f"column {col.name}: unsupported DATA_TYPE {col.data_type}"
            )


def _bad_value(label: TableLabel, row: int, column: Column, field: str) -> str:
    """The error message for a field that cannot be converted (row is 1-based).
    src/fastreader.cpp builds exactly the same text."""
    return (
        f"{label.data_file.name}, row {row}, column {column.name}: "
        f"cannot read {field!r} as {column.data_type}"
    )


# --- Python backend (the reference) ----------------------------------------


def _convert(text: str, column: Column) -> object:
    """Convert one field to the Python value for the column's DATA_TYPE.

    Raises ValueError if the text is not a valid value of that type.
    """
    if column.data_type in ("ASCII_REAL", "ASCII_INTEGER") and "_" in text:
        # float() and int() accept "1_000" (Python syntax); PDS3 numbers do not.
        raise ValueError("underscore in a number")
    if column.data_type == "ASCII_REAL":
        return float(text)
    if column.data_type == "ASCII_INTEGER":
        value = int(text)
        if not INT64_MIN <= value <= INT64_MAX:  # would overflow the int64 column
            raise ValueError("outside the int64 range")
        return value
    if column.data_type == "TIME":
        text = text.strip()
        if not TIME_PATTERN.fullmatch(text):
            raise ValueError("not YYYY-MM-DDThh:mm:ss.fff")
        # strptime then checks the calendar (month, day of month, hour...).
        # The labels state that times are UTC, so we attach the UTC zone.
        return datetime.strptime(text, TIME_FORMAT).replace(tzinfo=UTC)
    return text.strip()  # CHARACTER: fixed-width text is padded with spaces


def _check_layout(label: TableLabel, data: bytes) -> None:
    """Fail if the file size, the record endings or the encoding are wrong."""
    expected = label.rows * label.row_bytes
    if len(data) != expected:
        raise ReaderError(
            f"{label.data_file.name}: table is {len(data)} bytes, label announces "
            f"{label.rows} rows x {label.row_bytes} bytes = {expected}"
        )
    for i in range(label.rows):
        end = (i + 1) * label.row_bytes
        if data[end - 2 : end] != b"\r\n":
            raise ReaderError(
                f"{label.data_file.name}: row {i + 1} does not end with CR LF"
            )
    if not data.isascii():  # PDS3 ASCII tables must be pure ASCII
        position = next(i for i, byte in enumerate(data) if byte >= 0x80)
        raise ReaderError(
            f"{label.data_file.name}: row {position // label.row_bytes + 1} "
            "contains a non-ASCII byte"
        )


def _read_python(data: bytes, label: TableLabel) -> dict[str, object]:
    """Check the table, convert it field by field, return one array per column."""
    _check_layout(label, data)
    text = data.decode("ascii")

    values: dict[str, list[object]] = {c.name: [] for c in label.columns}
    for i in range(label.rows):
        row = text[i * label.row_bytes : (i + 1) * label.row_bytes]
        for col in label.columns:
            # START_BYTE is 1-based, Python slices are 0-based.
            field = row[col.start_byte - 1 : col.start_byte - 1 + col.bytes]
            try:
                values[col.name].append(_convert(field, col))
            except ValueError:
                raise ReaderError(_bad_value(label, i + 1, col, field)) from None

    columns: dict[str, object] = {}
    for col in label.columns:  # give each column an explicit dtype
        if col.data_type == "TIME":
            columns[col.name] = pd.to_datetime(values[col.name], utc=True).as_unit("us")
        elif col.data_type == "ASCII_REAL":
            columns[col.name] = np.array(values[col.name], dtype="float64")
        elif col.data_type == "ASCII_INTEGER":
            columns[col.name] = np.array(values[col.name], dtype="int64")
        else:
            columns[col.name] = values[col.name]
    return columns


# --- C++ backend -----------------------------------------------------------


def _read_cpp(data: memoryview, label: TableLabel) -> dict[str, object]:
    """Same as _read_python, done by mip._fastreader."""
    specs = [(c.name, c.data_type, c.start_byte, c.bytes) for c in label.columns]
    try:
        columns = _fastreader.parse_table(
            data, label.rows, label.row_bytes, specs, label.data_file.name
        )
    except _fastreader.TableError as error:
        raise ReaderError(str(error)) from None
    for col in label.columns:
        if col.data_type == "TIME":  # int64 microseconds since 1970, UTC
            us = columns[col.name].view("datetime64[us]")
            columns[col.name] = pd.to_datetime(us, utc=True)
    return columns


# --- Entry point -----------------------------------------------------------


def read_table(
    label_path: Path, time_column: str, backend: str = "python"
) -> tuple[pd.DataFrame, TableLabel]:
    """Read the table described by ``label_path``.

    Returns the DataFrame, indexed by ``time_column`` (UTC timestamps), and the
    parsed label (needed later for missing constants and provenance).
    Rows are kept in file order. ``backend`` is "python" or "cpp".
    """
    label = read_label(label_path)
    _check_label(label, time_column)
    backend = resolve_backend(backend)

    data = label.data_file.read_bytes()
    if backend == "cpp":
        # A memoryview slice skips the header bytes without copying the table.
        columns = _read_cpp(memoryview(data)[label.data_offset :], label)
    else:
        columns = _read_python(data[label.data_offset :], label)
    df = pd.DataFrame(columns).set_index(time_column)

    logger.info("read %s: %d rows (%s reader)", label.data_file.name, len(df), backend)
    return df, label
