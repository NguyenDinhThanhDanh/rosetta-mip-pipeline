"""The C++ backend must behave exactly like the Python one.

Same DataFrame, value for value (no float tolerance), or the same ReaderError
with the same message. Checked on the fixture, on a list of tricky fields, and
on thousands of random ones (a fixed seed, so every run tests the same cases).
"""

import random
import string
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from mip import reader
from mip.label import Column, TableLabel
from mip.reader import ReaderError, read_table
from tests.conftest import FIXTURES

needs_cpp = pytest.mark.skipif(
    reader._fastreader is None, reason="C++ reader not built (pip install -e .)"
)


# --- Helpers ---------------------------------------------------------------


def make_label(columns: list[Column], rows: int, row_bytes: int) -> TableLabel:
    """A label built in memory, for tables that exist only as bytes."""
    return TableLabel(
        label_path=Path("random.lbl"),
        keywords={"RECORD_TYPE": "FIXED_LENGTH"},
        table_name="TABLE",
        table_keywords={"INTERCHANGE_FORMAT": "ASCII"},
        data_file=Path("random.tab"),
        data_offset=0,
        rows=rows,
        row_bytes=row_bytes,
        columns=columns,
    )


def outcome(read, data: bytes, label: TableLabel) -> pd.DataFrame | str:
    """What a backend gives: its DataFrame, or its error message."""
    try:
        return pd.DataFrame(read(data, label))
    except ReaderError as error:
        return str(error)


def assert_same_outcome(data: bytes, label: TableLabel) -> None:
    py = outcome(reader._read_python, data, label)
    cpp = outcome(reader._read_cpp, memoryview(data), label)
    if isinstance(py, str) or isinstance(cpp, str):
        assert cpp == py, f"input {data!r}"
        return
    pd.testing.assert_frame_equal(cpp, py, check_exact=True, obj=f"input {data!r}")
    for name in py.select_dtypes("float64"):  # 0.0 == -0.0, so check the sign too
        assert (np.signbit(cpp[name]) == np.signbit(py[name])).all(), f"input {data!r}"


def one_field_table(data_type: str, field: str) -> tuple[bytes, TableLabel]:
    """A one-row table holding one field, exactly as given."""
    column = Column("X", data_type, start_byte=1, bytes=len(field))
    return (field + "\r\n").encode("ascii"), make_label([column], 1, len(field) + 2)


# --- The fixture -----------------------------------------------------------


@needs_cpp
def test_fixture_gives_identical_dataframes():
    py, _ = read_table(FIXTURES / "tiny.lbl", "UTC_TIME", backend="python")
    cpp, _ = read_table(FIXTURES / "tiny.lbl", "UTC_TIME", backend="cpp")
    pd.testing.assert_frame_equal(cpp, py, check_exact=True)


CORRUPTIONS = {
    "wrong size": lambda b: b[:-45],
    "missing CR": lambda b: b.replace(b"\r\n", b" \n"),
    "non-ASCII byte": lambda b: b.replace(b"SDL", b"SD\xc9"),
    "bad number": lambda b: b.replace(b"  30.00", b"  3x.00"),
    "bad time": lambda b: b.replace(b"2020-01-01T00:00:10", b"2020-13-01T00:00:10"),
}


@needs_cpp
@pytest.mark.parametrize("corruption", CORRUPTIONS)
def test_same_error_type_and_message(fixture_copy, corruption):
    tab = fixture_copy / "tiny.tab"
    tab.write_bytes(CORRUPTIONS[corruption](tab.read_bytes()))
    errors = {}
    for backend in reader.BACKENDS:
        with pytest.raises(ReaderError) as error:
            read_table(fixture_copy / "tiny.lbl", "UTC_TIME", backend=backend)
        errors[backend] = error.value
    assert type(errors["cpp"]) is type(errors["python"])
    assert str(errors["cpp"]) == str(errors["python"])


# --- Tricky fields: where Python's parsers and C++'s differ by default -----

TRICKY = {
    "ASCII_REAL": [
        "+5",  # from_chars refuses '+', float() accepts it
        "+-5",
        "-nan",
        "nan(1)",  # C syntax: from_chars accepts it, float() does not
        "1_000",  # float() accepts it, the reader refuses it
        "1e400",  # overflow: float() gives inf
        "-1e400",
        "1e-400",  # underflow: float() gives 0.0
        "4.9e-324",  # smallest subnormal
        "5.e3",
        ".",
        "Infinity",
        "\x0b2.5\t",  # vertical tab: whitespace for float()
        "\x1c2.5",  # 0x1C: whitespace for str.strip(), not for float()
        "0x10",
        " ",
        "1'2",  # error messages must quote the field like repr()
        '1"2',
        "1'\"\\2",
        "\x7f\x00",
    ],
    "ASCII_INTEGER": [
        "+7",
        "007",
        "-0",
        "+-1",
        "1_0",
        "1.0",
        "9223372036854775807",  # int64 maximum
        "9223372036854775808",  # one more: refused, it does not fit
        "-9223372036854775808",  # int64 minimum
    ],
    "TIME": [
        "2016-02-29T23:59:59.999999",  # leap day, 6 fraction digits
        "2014-02-29T00:00:00.000",  # not a leap year
        "1900-02-29T00:00:00.000",  # century: not a leap year
        "2000-02-29T00:00:00.000",  # 400 years: leap year
        "2014-11-09T04:05:60.000",  # second 60 refused
        "2014-11-09t04:05:57.309",  # strptime ignores case, the reader does not
        "2014-11-09T04:05:57.3091234",  # 7 fraction digits
        "2014-11-09T04:05:57.3",
        "0000-01-01T00:00:00.0",  # no year 0
        "0001-01-01T00:00:00.0",
        "9999-12-31T23:59:59.999999",
        "\x1c2014-11-09T04:05:57.309",
        "now",
    ],
    "CHARACTER": ["\x1fab\x0b", " a'b", 'a"b ', "\t", "x\x00y"],
}


@needs_cpp
@pytest.mark.parametrize(
    ("data_type", "field"),
    [(t, f) for t, fields in TRICKY.items() for f in fields],
)
def test_tricky_field(data_type, field):
    assert_same_outcome(*one_field_table(data_type, field))


# --- Random fields ---------------------------------------------------------

# One row: four fields separated by a space, then CR LF.
LAYOUT = [
    Column("T", "TIME", start_byte=1, bytes=28),
    Column("R", "ASCII_REAL", start_byte=30, bytes=24),
    Column("I", "ASCII_INTEGER", start_byte=55, bytes=21),
    Column("C", "CHARACTER", start_byte=77, bytes=6),
]
ROW_BYTES = 84


def valid_value(rng: random.Random, data_type: str) -> str:
    if data_type == "TIME":
        t = datetime(1990, 1, 1) + timedelta(seconds=rng.uniform(0, 1.5e9))
        return t.strftime("%Y-%m-%dT%H:%M:%S.%f")[: 20 + rng.randint(1, 6)]
    if data_type == "ASCII_REAL":
        x = rng.choice([-1, 1]) * 10 ** rng.uniform(-6, 9)
        return rng.choice([f"{x:.2f}", f"{x:.3E}", repr(x), f"{x:g}"])
    if data_type == "ASCII_INTEGER":
        return str(rng.randint(-(10**18), 10**18))
    return rng.choice(["LDL", "SDL", "Burst", ""])


ALPHABETS = {
    "TIME": "0123456789-T:. tZ\x0b\x1f",
    "ASCII_REAL": "0123456789+-.eE_ infatyNI(\t\x0b\x1c'\"\\x",
    "ASCII_INTEGER": "0123456789+-_ .e\t\x1c",
    "CHARACTER": string.printable + "\x00\x1c\x1f\x7f",
}


def random_field(rng: random.Random, column: Column) -> str:
    """A valid value, a mutated one, a tricky one or random characters,
    padded on either side to the column width."""
    alphabet = ALPHABETS[column.data_type]
    pick = rng.random()
    if pick < 0.3:
        text = valid_value(rng, column.data_type)
    elif pick < 0.6:  # change, insert or delete 1 to 3 characters
        chars = list(valid_value(rng, column.data_type))
        for _ in range(rng.randint(1, 3)):
            pos = rng.randint(0, len(chars))
            action = rng.choice("cid")
            if action == "i":
                chars.insert(pos, rng.choice(alphabet))
            elif pos < len(chars):
                if action == "c":
                    chars[pos] = rng.choice(alphabet)
                else:
                    del chars[pos]
        text = "".join(chars)
    elif pick < 0.8:
        text = rng.choice(TRICKY[column.data_type])
    else:
        n = rng.randint(0, column.bytes)
        text = "".join(rng.choice(alphabet) for _ in range(n))
    text = text[: column.bytes]
    return text.rjust(column.bytes) if rng.random() < 0.5 else text.ljust(column.bytes)


def valid_field(rng: random.Random, column: Column) -> str:
    text = valid_value(rng, column.data_type)
    assert len(text) <= column.bytes, f"{text!r} does not fit in {column.name}"
    return text.rjust(column.bytes)


def random_row(rng: random.Random) -> str:
    """One random field in a random column, valid values in the others (the
    reader stops at the first error, so a bad field would hide the rest)."""
    target = rng.choice(LAYOUT)
    fields = [(random_field if c is target else valid_field)(rng, c) for c in LAYOUT]
    return " ".join(fields) + "\r\n"


def table(rows: list[str]) -> tuple[bytes, TableLabel]:
    return "".join(rows).encode("ascii"), make_label(LAYOUT, len(rows), ROW_BYTES)


@needs_cpp
def test_random_fields_give_the_same_result_or_error():
    rng = random.Random(20261205)
    for _ in range(3000):
        assert_same_outcome(*table([random_row(rng) for _ in range(rng.randint(1, 3))]))


@needs_cpp
def test_many_valid_rows_give_bit_identical_values():
    rng = random.Random(42)
    rows = [" ".join(valid_field(rng, c) for c in LAYOUT) + "\r\n" for _ in range(5000)]
    data, label = table(rows)
    assert len(pd.DataFrame(reader._read_python(data, label))) == 5000  # no error
    assert_same_outcome(data, label)


@needs_cpp
def test_empty_table():
    assert_same_outcome(*table([]))


# --- Fallback and argument checks ------------------------------------------


def test_cpp_falls_back_to_python_with_a_warning(monkeypatch, caplog):
    monkeypatch.setattr(reader, "_fastreader", None)  # as if never built
    with caplog.at_level("WARNING", logger="mip.reader"):
        df, _ = read_table(FIXTURES / "tiny.lbl", "UTC_TIME", backend="cpp")
    assert "C++ reader not built" in caplog.text
    expected, _ = read_table(FIXTURES / "tiny.lbl", "UTC_TIME", backend="python")
    pd.testing.assert_frame_equal(df, expected, check_exact=True)


@needs_cpp
def test_cpp_refuses_bad_arguments():
    # mip.reader never passes these; the C++ checks anyway instead of reading
    # outside the buffer.
    parse = reader._fastreader.parse_table
    row = b"ab\r\n"
    with pytest.raises(ValueError, match="unsupported DATA_TYPE FLOAT"):
        parse(row, 1, 4, [("X", "FLOAT", 1, 2)], "f.tab")
    with pytest.raises(ValueError, match="column X does not fit in a row"):
        parse(row, 1, 4, [("X", "ASCII_REAL", 3, 5)], "f.tab")
    with pytest.raises(ValueError, match="column X does not fit in a row"):
        parse(row, 1, 4, [("X", "ASCII_REAL", 0, 1)], "f.tab")
    with pytest.raises(ValueError, match="contiguous buffer of bytes"):
        parse(memoryview(row * 2)[::2], 1, 4, [], "f.tab")
