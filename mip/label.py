"""Minimal parser for PDS3 detached labels (.LBL) describing one ASCII table.

A PDS3 label is a list of ``KEY = VALUE`` statements. ``OBJECT = X`` ...
``END_OBJECT = X`` opens and closes a nested block, and the label ends with
``END``. Values may be quoted strings spanning several lines, parenthesised
lists such as ``("FILE.TAB", 1 <BYTES>)``, or sets in braces such as
``{"RPCMIP", "RPCLAP"}``; lists and sets may also span several lines.

This module reads only what the pipeline needs: the top-level keywords,
the single TABLE object, its pointer to the data file, and its COLUMN
objects (either inline or in a separate ``^STRUCTURE`` .FMT file).
Anything it does not understand raises ``LabelError`` instead of being
guessed.
"""

import re
from dataclasses import dataclass, field
from pathlib import Path


class LabelError(ValueError):
    """The label is malformed or uses a feature this parser does not support."""


@dataclass(frozen=True)
class Column:
    """One COLUMN object. Byte positions are 1-based, as written in the label."""

    name: str
    data_type: str
    start_byte: int
    bytes: int
    unit: str | None = None
    format: str | None = None
    description: str | None = None
    missing_constant: str | None = None  # kept as text; the reader converts it


@dataclass(frozen=True)
class TableLabel:
    """What the reader needs to know about one data table."""

    label_path: Path
    keywords: dict[str, str]  # top-level keywords, quotes removed
    table_name: str  # e.g. "DENSITY_TABLE"
    table_keywords: dict[str, str]  # keywords of the TABLE object, quotes removed
    data_file: Path  # the .TAB file the label points to
    data_offset: int  # 0-based byte offset of the table inside data_file
    rows: int
    row_bytes: int
    columns: list[Column] = field(default_factory=list)
    structure_file: Path | None = None  # the .FMT file, if any


# --- Generic ODL parsing ---------------------------------------------------


@dataclass
class _Block:
    """One OBJECT block (or the whole label): its keywords and nested blocks."""

    name: str
    keywords: dict[str, str] = field(default_factory=dict)
    children: list["_Block"] = field(default_factory=list)


def _is_complete(value: str) -> bool:
    """A value is complete when its quotes, parentheses and braces are balanced.

    Brackets inside quoted strings are ordinary text (a description may well
    contain an unmatched ')'), so they are removed before counting.
    """
    if value.count('"') % 2 != 0:
        return False
    outside = re.sub(r'"[^"]*"', "", value)
    parens_ok = outside.count("(") == outside.count(")")
    braces_ok = outside.count("{") == outside.count("}")
    return parens_ok and braces_ok


def _statements(text: str) -> list[tuple[str, str]]:
    """Split label text into (key, raw value) pairs, joining multi-line values."""
    statements: list[tuple[str, str]] = []
    key, value = None, None  # a value still waiting for its closing quote/paren

    for line_no, line in enumerate(text.splitlines(), start=1):
        line = re.sub(r"/\*.*?\*/", "", line).rstrip()  # drop /* comments */

        if key is not None:  # continuation of a multi-line value
            value += "\n" + line
            if _is_complete(value):
                statements.append((key, value))
                key, value = None, None
            continue

        stripped = line.strip()
        if not stripped:
            continue
        if stripped == "END":
            break
        if "=" not in stripped:
            raise LabelError(
                f"line {line_no}: expected 'KEY = VALUE', got {stripped!r}"
            )

        k, v = (part.strip() for part in stripped.split("=", 1))
        if _is_complete(v):
            statements.append((k, v))
        else:
            key, value = k, v

    if key is not None:
        raise LabelError(f"value of {key} is never closed (missing quote, ')' or '}}')")
    return statements


def _parse_odl(text: str) -> _Block:
    """Build the tree of OBJECT blocks from label text."""
    root = _Block("ROOT")
    stack = [root]

    for key, value in _statements(text):
        current = stack[-1]
        if key == "OBJECT":
            block = _Block(value)
            current.children.append(block)
            stack.append(block)
        elif key == "END_OBJECT":
            if len(stack) == 1:
                raise LabelError(f"END_OBJECT = {value} without a matching OBJECT")
            if value and value != current.name:
                raise LabelError(f"END_OBJECT = {value} closes OBJECT = {current.name}")
            stack.pop()
        else:
            if key in current.keywords:
                raise LabelError(f"keyword {key} appears twice in {current.name}")
            current.keywords[key] = value

    if len(stack) != 1:
        raise LabelError(f"OBJECT = {stack[-1].name} is never closed")
    return root


def _unquote(value: str) -> str:
    """Remove surrounding quotes and collapse whitespace of multi-line strings."""
    if len(value) >= 2 and value[0] == value[-1] == '"':
        return " ".join(value[1:-1].split())
    return value


# --- Table-specific helpers ------------------------------------------------


def find_file(directory: Path, name: str) -> Path:
    """Find ``name`` in ``directory``, ignoring case.

    Labels give file names in upper case, but archive mirrors often serve
    them in lower case, so an exact match is not enough.
    """
    exact = directory / name
    if exact.exists():
        return exact
    for candidate in directory.iterdir():
        if candidate.name.lower() == name.lower():
            return candidate
    raise FileNotFoundError(
        f"{name} not found in {directory} (case-insensitive search)"
    )


def _parse_pointer(value: str, record_bytes: int | None) -> tuple[str, int]:
    """Return (file name, 0-based byte offset) from a ^TABLE pointer value.

    Supported forms:
      "FILE.TAB"                -> offset 0
      ("FILE.TAB", n <BYTES>)   -> table starts at byte n (1-based)
      ("FILE.TAB", n)           -> table starts at record n (1-based)
    """
    match = re.fullmatch(r'"([^"]+)"', value)
    if match:
        return match.group(1), 0

    match = re.fullmatch(r'\(\s*"([^"]+)"\s*,\s*(\d+)\s*(<BYTES>)?\s*\)', value)
    if not match:
        raise LabelError(f"unsupported table pointer: {value!r}")
    name, start, in_bytes = match.group(1), int(match.group(2)), match.group(3)
    if in_bytes:
        return name, start - 1
    if record_bytes is None:
        raise LabelError("pointer counts records but RECORD_BYTES is missing")
    return name, (start - 1) * record_bytes


def _get_int(block: _Block, key: str) -> int:
    """Read a required integer keyword, with a clear error if absent or invalid."""
    if key not in block.keywords:
        raise LabelError(f"{block.name}: required keyword {key} is missing")
    try:
        return int(block.keywords[key])
    except ValueError:
        raise LabelError(f"{block.name}: {key} is not an integer") from None


def _make_column(block: _Block) -> Column:
    """Convert a COLUMN block into a Column."""
    if "ITEMS" in block.keywords:
        raise LabelError(f"column {block.keywords.get('NAME')}: ITEMS is not supported")

    def optional(key: str) -> str | None:
        return _unquote(block.keywords[key]) if key in block.keywords else None

    if "NAME" not in block.keywords or "DATA_TYPE" not in block.keywords:
        raise LabelError("COLUMN without NAME or DATA_TYPE")
    return Column(
        name=_unquote(block.keywords["NAME"]),
        data_type=_unquote(block.keywords["DATA_TYPE"]),
        start_byte=_get_int(block, "START_BYTE"),
        bytes=_get_int(block, "BYTES"),
        unit=optional("UNIT"),
        format=optional("FORMAT"),
        description=optional("DESCRIPTION"),
        missing_constant=optional("MISSING_CONSTANT"),
    )


def _check_columns(columns: list[Column], row_bytes: int) -> None:
    """Columns must fit inside a row and must not overlap."""
    previous_end = 0  # last byte (1-based) used by the previous column
    previous_name = None
    for col in sorted(columns, key=lambda c: c.start_byte):
        end = col.start_byte + col.bytes - 1
        if col.start_byte < 1 or col.bytes < 1:
            raise LabelError(f"column {col.name}: invalid START_BYTE or BYTES")
        if end > row_bytes:
            raise LabelError(
                f"column {col.name} ends at byte {end}, beyond ROW_BYTES = {row_bytes}"
            )
        if col.start_byte <= previous_end:
            raise LabelError(f"columns {previous_name} and {col.name} overlap")
        previous_end, previous_name = end, col.name


# --- Public entry point ----------------------------------------------------


def read_label(label_path: Path) -> TableLabel:
    """Parse a PDS3 label describing one ASCII table, and its .FMT file if any."""
    label_path = Path(label_path)
    root = _parse_odl(label_path.read_text(encoding="ascii"))
    keywords = {k: _unquote(v) for k, v in root.keywords.items()}

    tables = [
        b for b in root.children if b.name == "TABLE" or b.name.endswith("_TABLE")
    ]
    if len(tables) != 1:
        raise LabelError(f"expected exactly one TABLE object, found {len(tables)}")
    table = tables[0]

    pointer_key = "^" + table.name
    if pointer_key not in root.keywords:
        raise LabelError(f"no pointer {pointer_key} to the data file")
    record_bytes = (
        _get_int(root, "RECORD_BYTES") if "RECORD_BYTES" in root.keywords else None
    )
    data_name, data_offset = _parse_pointer(root.keywords[pointer_key], record_bytes)

    columns = [_make_column(b) for b in table.children if b.name == "COLUMN"]
    structure_file = None
    if "^STRUCTURE" in table.keywords:
        structure_file = find_file(
            label_path.parent, _unquote(table.keywords["^STRUCTURE"])
        )
        fmt_root = _parse_odl(structure_file.read_text(encoding="ascii"))
        columns += [_make_column(b) for b in fmt_root.children if b.name == "COLUMN"]

    row_bytes = _get_int(table, "ROW_BYTES")
    if "COLUMNS" in table.keywords and len(columns) != _get_int(table, "COLUMNS"):
        raise LabelError(
            f"label announces {table.keywords['COLUMNS']} columns, found {len(columns)}"
        )
    _check_columns(columns, row_bytes)

    return TableLabel(
        label_path=label_path,
        keywords=keywords,
        table_name=table.name,
        table_keywords={k: _unquote(v) for k, v in table.keywords.items()},
        data_file=find_file(label_path.parent, data_name),
        data_offset=data_offset,
        rows=_get_int(table, "ROWS"),
        row_bytes=row_bytes,
        columns=columns,
        structure_file=structure_file,
    )
