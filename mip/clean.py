"""Validation and cleaning rules, with a report of what each rule did.

Each rule is a small function taking a DataFrame and returning the new
DataFrame plus a count, so it can be tested on its own. ``clean`` applies
them in a fixed order and builds the report:

    rows_in
    -> removed: rows dropped, per rule
    -> flagged: rows kept but marked, per rule
    -> rows_out  (always rows_in minus the total removed)

Rules (see docs/DATA_NOTES.md for why):
  1. missing_value         values equal to the label's MISSING_CONSTANT become
                           NaN; rows whose main value is then NaN are removed
  2. duplicate_row         exact copies (same time, same values): keep one
  3. conflicting_duplicate same time, different values: remove all of them,
                           since we cannot tell which one is right
  4. out_of_order          times not increasing: detected, counted, then sorted
                           (sorting removes nothing)
  5. impossible_value      value <= 0 or uncertainty < 0: removed
  6. quality_out_of_range  a quality index outside its documented 0-1 range:
                           flagged in column QUALITY_OUT_OF_RANGE, NOT removed
                           (decision recorded in DATA_NOTES section 7)
"""

import logging

import pandas as pd

from mip.label import Column

logger = logging.getLogger(__name__)

FLAG_COLUMN = "QUALITY_OUT_OF_RANGE"


def replace_missing_constants(
    df: pd.DataFrame, columns: list[Column]
) -> tuple[pd.DataFrame, dict[str, int]]:
    """Replace each column's MISSING_CONSTANT by NaN (None for text columns).

    Returns the new DataFrame and the number of values replaced per column.
    Columns without a MISSING_CONSTANT in the label are left untouched.
    """
    df = df.copy()
    replaced: dict[str, int] = {}
    for col in columns:
        if col.missing_constant is None or col.name not in df.columns:
            continue
        if col.data_type == "ASCII_REAL":
            constant: object = float(col.missing_constant)
        elif col.data_type == "ASCII_INTEGER":
            constant = int(col.missing_constant)
        else:
            constant = col.missing_constant
        is_missing = df[col.name] == constant
        replaced[col.name] = int(is_missing.sum())
        df[col.name] = df[col.name].mask(is_missing)  # mask() puts NaN where True
    return df, replaced


def drop_missing_values(
    df: pd.DataFrame, value_column: str
) -> tuple[pd.DataFrame, int]:
    """Remove rows whose main value is NaN."""
    keep = df[value_column].notna()
    return df[keep], int((~keep).sum())


def drop_duplicate_rows(df: pd.DataFrame) -> tuple[pd.DataFrame, int]:
    """Remove exact copies of a row (same timestamp and same values), keeping one."""
    # duplicated() ignores the index, so include the timestamp as a column.
    is_copy = df.reset_index().duplicated(keep="first").to_numpy()
    return df[~is_copy], int(is_copy.sum())


def drop_conflicting_duplicates(df: pd.DataFrame) -> tuple[pd.DataFrame, int]:
    """Remove every row whose timestamp appears more than once.

    Call this after drop_duplicate_rows: the rows left sharing a timestamp
    then have different values, and none of them can be trusted over the others.
    """
    shared = df.index.duplicated(keep=False)  # keep=False marks all of them
    return df[~shared], int(shared.sum())


def sort_by_time(df: pd.DataFrame) -> tuple[pd.DataFrame, int]:
    """Count the rows whose time is earlier than the previous row, then sort.

    The count is reported so that a disordered input is never fixed silently.
    """
    steps_back = int((df.index.to_series().diff() < pd.Timedelta(0)).sum())
    return df.sort_index(kind="stable"), steps_back


def drop_impossible_values(
    df: pd.DataFrame, value_column: str, uncertainty_column: str | None
) -> tuple[pd.DataFrame, int]:
    """Remove rows with a value <= 0 or a negative uncertainty.

    A density cannot be zero or negative, and neither can an uncertainty.
    No upper bound is applied: that would need physics the data does not give.
    """
    impossible = df[value_column] <= 0
    if uncertainty_column is not None:
        impossible |= df[uncertainty_column] < 0
    return df[~impossible], int(impossible.sum())


def flag_quality_out_of_range(
    df: pd.DataFrame, quality_columns: list[str]
) -> tuple[pd.DataFrame, int]:
    """Add a boolean FLAG_COLUMN, True when any quality index is outside 0-1."""
    df = df.copy()
    out = pd.Series(False, index=df.index)
    for name in quality_columns:
        out |= (df[name] < 0) | (df[name] > 1)
    df[FLAG_COLUMN] = out
    return df, int(out.sum())


def clean(
    df: pd.DataFrame,
    columns: list[Column],
    value_column: str,
    uncertainty_column: str | None = None,
    quality_columns: list[str] | None = None,
) -> tuple[pd.DataFrame, dict]:
    """Apply all rules in order. Returns the cleaned DataFrame and the report."""
    report: dict = {"rows_in": len(df), "removed": {}, "flagged": {}}

    df, report["missing_constants_replaced"] = replace_missing_constants(df, columns)
    df, report["removed"]["missing_value"] = drop_missing_values(df, value_column)
    df, report["removed"]["duplicate_row"] = drop_duplicate_rows(df)
    df, report["removed"]["conflicting_duplicate"] = drop_conflicting_duplicates(df)
    df, report["out_of_order_detected"] = sort_by_time(df)
    df, report["removed"]["impossible_value"] = drop_impossible_values(
        df, value_column, uncertainty_column
    )
    df, report["flagged"]["quality_out_of_range"] = flag_quality_out_of_range(
        df, quality_columns or []
    )

    report["rows_out"] = len(df)
    # Bookkeeping check: every row that went in is either out or counted as removed.
    total_removed = sum(report["removed"].values())
    if report["rows_in"] - total_removed != report["rows_out"]:
        raise RuntimeError(f"cleaning report does not add up: {report}")

    logger.info(
        "cleaning: %d rows in, %d removed, %d out, %d flagged",
        report["rows_in"],
        total_removed,
        report["rows_out"],
        report["flagged"]["quality_out_of_range"],
    )
    return df, report
