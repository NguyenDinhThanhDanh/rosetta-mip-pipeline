"""Compare MIP electron density with the cross-calibrated MIP/LAP density.

Published values only: the module aligns the two series, computes their ratio
and difference, and summarises them. It does not interpret the physics.

Two ways of aligning the series:

  * windows: both series are resampled into the same fixed windows
    (``mip.resample``); a window is compared only if each side has at least
    ``min_count`` points. Every window left out is counted, by reason.
  * points: each MIP point is matched to the nearest cross-calibrated point
    within a time tolerance (``pandas.merge_asof``). Unmatched MIP points are
    kept with NaN and counted, never dropped silently.

Caveat (docs/DATA_NOTES.md section 9.5): the cross-calibrated density is
fitted to MIP, so the two series are not independent and part of their
agreement is built in.
"""

import logging
import math

import numpy as np
import pandas as pd

from mip.resample import resample

logger = logging.getLogger(__name__)


# --- Alignment -------------------------------------------------------------


def window_mode(modes: pd.Series, window: str) -> pd.Series:
    """MIP mode family per window: "LDL", "SDL", or "mixed" if both occur.

    Only the first three letters of the mode are used, because the two
    datasets spell sub-modes differently ("LDL FULL" vs "LDL_Full").
    Windows are the same as in ``mip.resample`` (left-closed, from midnight).
    """
    family = modes.str[:3]
    grouper = {"closed": "left", "label": "left", "origin": "start_day"}
    n_ldl = (family == "LDL").resample(window, **grouper).sum()
    n_sdl = (family == "SDL").resample(window, **grouper).sum()
    mode = pd.Series(None, index=n_ldl.index, dtype="object")
    mode[(n_ldl > 0) & (n_sdl == 0)] = "LDL"
    mode[(n_sdl > 0) & (n_ldl == 0)] = "SDL"
    mode[(n_ldl > 0) & (n_sdl > 0)] = "mixed"
    return mode


def align_windows(
    mip_stats: pd.DataFrame, cc_stats: pd.DataFrame, min_count: int
) -> tuple[pd.DataFrame, dict]:
    """Join two ``resample`` outputs on their windows; keep well-filled ones.

    Returns the kept windows (columns mip_mean, mip_std, mip_count,
    crosscal_mean, crosscal_std, crosscal_count) and the counts of windows
    with data on each side, on both sides, left out, and kept.
    """
    joined = mip_stats.add_prefix("mip_").join(
        cc_stats.add_prefix("crosscal_"), how="outer"
    )
    # A window present on one side only has NaN counts on the other: 0 points.
    for side in ("mip_count", "crosscal_count"):
        joined[side] = joined[side].fillna(0).astype("int64")

    has_mip = joined["mip_count"] > 0
    has_cc = joined["crosscal_count"] > 0
    both = has_mip & has_cc
    enough = (joined["mip_count"] >= min_count) & (
        joined["crosscal_count"] >= min_count
    )
    kept = joined[both & enough]

    counts = {
        "windows_with_mip": int(has_mip.sum()),
        "windows_with_crosscal": int(has_cc.sum()),
        "windows_with_both": int(both.sum()),
        "excluded_below_min_count": int((both & ~enough).sum()),
        "windows_compared": len(kept),
    }
    if kept.empty:
        logger.warning("no window has at least %d points in both datasets", min_count)
    return kept, counts


def match_points(
    mip: pd.Series, crosscal: pd.Series, tolerance: str
) -> tuple[pd.DataFrame, dict]:
    """Match each MIP point to the nearest cross-calibrated point in time.

    Both series must have a sorted DatetimeIndex. Returns one row per MIP
    point with columns mip, crosscal and crosscal_time (NaN / NaT when no
    cross-calibrated point lies within ``tolerance``), and the counts.
    """
    left = mip.rename("mip").to_frame()
    right = crosscal.rename("crosscal").to_frame()
    right["crosscal_time"] = right.index
    matched = pd.merge_asof(
        left,
        right,
        left_index=True,
        right_index=True,
        direction="nearest",
        tolerance=pd.Timedelta(tolerance),
    )
    n_matched = int(matched["crosscal"].notna().sum())
    counts = {
        "mip_points": len(matched),
        "matched": n_matched,
        "unmatched": len(matched) - n_matched,
    }
    if n_matched == 0:
        logger.warning("no MIP point has a cross-calibrated point within %s", tolerance)
    return matched, counts


# --- Metrics ---------------------------------------------------------------


def add_ratio_columns(df: pd.DataFrame, mip_col: str, cc_col: str) -> pd.DataFrame:
    """Add ratio = mip / crosscal, difference = mip - crosscal, log10_ratio.

    log10_ratio is the useful one: densities span orders of magnitude, and a
    factor 2 above or below gives +0.30 or -0.30, symmetric around 0.
    Rows where either value is missing get NaN.
    """
    df = df.copy()
    df["ratio"] = df[mip_col] / df[cc_col]
    df["difference"] = df[mip_col] - df[cc_col]
    df["log10_ratio"] = np.log10(df["ratio"])
    return df


def _number(x: float) -> float | None:
    """JSON-friendly number: None instead of NaN."""
    return None if x is None or math.isnan(x) else float(x)


def summarize(df: pd.DataFrame, mip_col: str, cc_col: str) -> dict:
    """Summary of the rows where both values exist.

    Ratio: median and interquartile range (25th and 75th percentiles).
    Correlation on log10 values: Pearson, and Spearman computed as the
    Pearson correlation of the ranks (ties get their average rank).
    Correlations need at least 3 pairs, otherwise they are None.
    """
    pairs = df[[mip_col, cc_col, "ratio", "log10_ratio"]].dropna()
    n = len(pairs)
    if n == 0:
        return {"n": 0}
    log_mip = np.log10(pairs[mip_col])
    log_cc = np.log10(pairs[cc_col])
    enough = n >= 3
    return {
        "n": n,
        "median_ratio": _number(pairs["ratio"].median()),
        "ratio_q25": _number(pairs["ratio"].quantile(0.25)),
        "ratio_q75": _number(pairs["ratio"].quantile(0.75)),
        "median_log10_ratio": _number(pairs["log10_ratio"].median()),
        "pearson_log10": _number(log_mip.corr(log_cc)) if enough else None,
        "spearman_log10": (
            _number(log_mip.rank().corr(log_cc.rank())) if enough else None
        ),
    }


def summarize_groups(
    df: pd.DataFrame, mip_col: str, cc_col: str, mode_col: str = "mode"
) -> dict:
    """Summaries overall, per UTC day, and per MIP mode family."""
    days = df.index.strftime("%Y-%m-%d")
    result = {
        "overall": summarize(df, mip_col, cc_col),
        "by_day": {
            day: summarize(group, mip_col, cc_col)
            for day, group in df.groupby(days, sort=True)
        },
    }
    if mode_col in df:
        result["by_mode"] = {
            str(mode): summarize(group, mip_col, cc_col)
            for mode, group in df.groupby(df[mode_col], sort=True)
        }
    return result


# --- Whole comparison ------------------------------------------------------

CAVEAT = (
    "The cross-calibrated MIP/LAP density is fitted to the MIP densities "
    "(cross-calibration report sections 2.1, 4.1, 4.3.3), so the two series are "
    "not independent and part of their agreement is built in. Published values "
    "only; no physical interpretation."
)

WINDOW_COLUMNS = [
    "mode",
    "mip_mean",
    "mip_std",
    "mip_count",
    "crosscal_mean",
    "crosscal_std",
    "crosscal_count",
    "ratio",
    "difference",
    "log10_ratio",
]


def compare_datasets(
    mip: pd.DataFrame,
    crosscal: pd.DataFrame,
    mip_columns: dict,
    crosscal_columns: dict,
    window: str,
    min_count: int,
    tolerance: str,
) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    """Run both alignments on two cleaned datasets and summarise them.

    ``mip_columns`` / ``crosscal_columns`` are the column names from
    config.yaml ("value", and "mode" for MIP). Returns the compared windows,
    the matched points (one row per MIP point) and the statistics dict that
    is written to comparison_stats.json.
    """
    mip_value = mip[mip_columns["value"]]
    cc_value = crosscal[crosscal_columns["value"]]
    mip_mode = mip[mip_columns["mode"]]

    # Windows: same resampling as the main run, then join on the window start.
    windows, window_counts = align_windows(
        resample(mip, mip_columns["value"], window),
        resample(crosscal, crosscal_columns["value"], window),
        min_count,
    )
    windows = windows.join(window_mode(mip_mode, window).rename("mode"))
    windows = add_ratio_columns(windows, "mip_mean", "crosscal_mean")[WINDOW_COLUMNS]

    # Points: nearest cross-calibrated point for every MIP point.
    points, point_counts = match_points(mip_value, cc_value, tolerance)
    points["mode"] = mip_mode.str[:3]
    points = add_ratio_columns(points, "mip", "crosscal")

    stats = {
        "caveat": CAVEAT,
        "alignment": {"windows": window_counts, "points": point_counts},
        "windows": summarize_groups(windows, "mip_mean", "crosscal_mean"),
        "points": summarize_groups(points, "mip", "crosscal"),
    }
    return windows, points, stats
