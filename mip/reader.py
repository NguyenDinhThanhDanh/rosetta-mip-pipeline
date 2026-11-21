"""Load a fixed-width PDS3 ASCII table into a pandas DataFrame, using its label.

The reader trusts nothing: before converting any value it checks that the
data file has exactly the size the label announces, and that every row ends
with CR LF. Any value that cannot be converted to its declared type raises
``ReaderError`` naming the file, the row and the column.

The reader only converts types. It does not sort, deduplicate or replace
missing constants: those are cleaning rules (see ``mip.clean``), and are
counted in the cleaning report.
"""

import logging
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd

from mip.label import Column, TableLabel, read_label

logger = logging.getLogger(__name__)

# PDS3 TIME values in these products look like 2014-11-09T04:05:57.309.
TIME_FORMAT = "%Y-%m-%dT%H:%M:%S.%f"


class ReaderError(ValueError):
    """The data file does not match its label."""


def _convert(text: str, column: Column) -> object:
    """Convert one field to the Python type matching the column's DATA_TYPE.

    Raises ValueError if the text is not a valid value of that type.
    """
    if column.data_type == "ASCII_REAL":
        return float(text)
    if column.data_type == "ASCII_INTEGER":
        return int(text)
    if column.data_type == "TIME":
        # strptime is strict: the whole field must match TIME_FORMAT.
        # The labels state that times are UTC, so we attach the UTC zone.
        return datetime.strptime(text.strip(), TIME_FORMAT).replace(tzinfo=UTC)
    if column.data_type == "CHARACTER":
        return text.strip()  # fixed-width text is padded with spaces
    raise ReaderError(f"column {column.name}: unsupported DATA_TYPE {column.data_type}")


def _check_layout(label: TableLabel, data: bytes) -> None:
    """Fail if the file size or the record endings do not match the label."""
    if label.keywords.get("RECORD_TYPE") != "FIXED_LENGTH":
        raise ReaderError(
            f"{label.label_path.name}: only FIXED_LENGTH records are supported"
        )
    if label.table_keywords.get("INTERCHANGE_FORMAT") != "ASCII":
        raise ReaderError(f"{label.label_path.name}: only ASCII tables are supported")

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


def read_table(label_path: Path, time_column: str) -> tuple[pd.DataFrame, TableLabel]:
    """Read the table described by ``label_path``.

    Returns the DataFrame, indexed by ``time_column`` (UTC timestamps), and the
    parsed label (needed later for missing constants and provenance).
    Rows are kept in file order.
    """
    label = read_label(label_path)
    columns_by_name = {c.name: c for c in label.columns}
    if time_column not in columns_by_name:
        raise ReaderError(f"{label.label_path.name}: no column named {time_column}")
    if columns_by_name[time_column].data_type != "TIME":
        raise ReaderError(f"{time_column} is not a TIME column")

    raw = label.data_file.read_bytes()[label.data_offset :]
    _check_layout(label, raw)
    text = raw.decode("ascii")  # PDS3 ASCII tables must be pure ASCII

    values: dict[str, list[object]] = {c.name: [] for c in label.columns}
    for i in range(label.rows):
        row = text[i * label.row_bytes : (i + 1) * label.row_bytes]
        for col in label.columns:
            # START_BYTE is 1-based, Python slices are 0-based.
            field = row[col.start_byte - 1 : col.start_byte - 1 + col.bytes]
            try:
                values[col.name].append(_convert(field, col))
            except ValueError as error:
                raise ReaderError(
                    f"{label.data_file.name}, row {i + 1}, column {col.name}: "
                    f"cannot read {field!r} as {col.data_type} ({error})"
                ) from None

    df = pd.DataFrame(values)
    for col in label.columns:  # give each column an explicit dtype
        if col.data_type == "TIME":
            df[col.name] = pd.to_datetime(df[col.name], utc=True)
        elif col.data_type == "ASCII_REAL":
            df[col.name] = df[col.name].astype("float64")
        elif col.data_type == "ASCII_INTEGER":
            df[col.name] = df[col.name].astype("int64")
    df = df.set_index(time_column)

    logger.info("read %s: %d rows", label.data_file.name, len(df))
    return df, label
