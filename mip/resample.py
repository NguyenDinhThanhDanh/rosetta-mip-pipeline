"""Fixed time-window statistics: mean, standard deviation and count per window.

Windows are half-open intervals [start, start + window), aligned on midnight
UTC, and labelled by their start time. A window with no measurement keeps
count = 0 and NaN for mean and std: gaps stay visible as gaps and are never
filled or interpolated.

Note (UG section 9.7): MIP cannot measure some densities (e.g. above about
350 cm^-3 in LDL mode), so a window mean only describes the values that
were measured. It is a summary of the published data, not of the plasma.
"""

import pandas as pd


def resample(df: pd.DataFrame, column: str, window: str = "10min") -> pd.DataFrame:
    """Return one row per window with columns ``mean``, ``std`` and ``count``.

    ``window`` is a pandas frequency string such as "10min" or "1h".
    ``std`` is the sample standard deviation (ddof=1), so it is NaN when a
    window holds a single value. The input must have a sorted DatetimeIndex,
    which ``mip.clean.clean`` guarantees.
    """
    if not isinstance(df.index, pd.DatetimeIndex):
        raise TypeError("resample needs a DatetimeIndex")
    if not df.index.is_monotonic_increasing:
        raise ValueError("index must be sorted; run the cleaning step first")

    windows = df[column].resample(
        window,
        closed="left",  # a point exactly on a boundary goes to the window it opens
        label="left",  # each window is named by its start time
        origin="start_day",  # boundaries aligned on midnight of the first day
    )
    stats = windows.agg(["mean", "std", "count"])
    stats["count"] = stats["count"].astype("int64")
    stats.index.name = "window_start"
    return stats
