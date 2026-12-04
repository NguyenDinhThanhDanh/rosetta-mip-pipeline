"""Plots: electron density over time, and the MIP vs MIP/LAP comparison.

Time plots use one panel per UTC day that has data, all panels on the same y
scale and the same 24 h x range, so days can be compared and long gaps between
days do not squeeze the plot. Within a day, empty windows are NaN, which
matplotlib draws as a break in the line: gaps are never bridged.

Figures are built with matplotlib.figure.Figure instead of pyplot: no global
state, and no display needed (CI).
"""

from pathlib import Path

import matplotlib.dates as mdates
import numpy as np
import pandas as pd
from matplotlib.axes import Axes
from matplotlib.figure import Figure

from mip.clean import FLAG_COLUMN

# How to display PDS3 unit strings on an axis (matplotlib mathtext).
# Only units actually met in our labels are listed; any other unit is shown
# exactly as the label writes it, so nothing is guessed.
DISPLAY_UNITS = {"CM^-3": "cm$^{-3}$"}

# One colour per MIP mode family in the comparison plots.
MODE_COLOURS = {"LDL": "tab:blue", "SDL": "tab:red", "mixed": "tab:purple"}


def display_unit(pds_unit: str) -> str:
    """Axis-friendly form of a label unit, or the unit unchanged if not listed."""
    return DISPLAY_UNITS.get(pds_unit, pds_unit)


# --- Shared helpers --------------------------------------------------------


def _day_panels(days: list[pd.Timestamp]) -> tuple[Figure, list[Axes]]:
    """A figure with one panel per day, stacked, sharing the y axis."""
    fig = Figure(figsize=(10, 2.6 * len(days)), layout="constrained")
    axes = fig.subplots(len(days), 1, sharey=True, squeeze=False)[:, 0]
    return fig, list(axes)


def _format_day_axis(ax: Axes, day: pd.Timestamp) -> None:
    """24 h x range starting at midnight UTC, ticks every 3 hours, date title."""
    ax.set_xlim(day, day + pd.Timedelta("1D"))
    ax.set_title(day.strftime("%Y-%m-%d"), loc="left", fontsize=9)
    ax.xaxis.set_major_locator(mdates.HourLocator(byhour=range(0, 24, 3)))
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%H:%M"))
    ax.grid(True, which="both", alpha=0.3)


def _figure_legend(fig: Figure, axes: list[Axes]) -> None:
    """One legend for the figure, gathering entries from every panel
    (an entry may exist on one day only)."""
    entries: dict[str, object] = {}
    for ax in axes:
        for handle, label in zip(*ax.get_legend_handles_labels(), strict=True):
            entries.setdefault(label, handle)
    fig.legend(entries.values(), entries.keys(), loc="outside lower center", ncols=3)


def _save(fig: Figure, out_path: Path) -> Path:
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=150)
    return out_path


def _empty_plot(message: str, out_path: Path) -> Path:
    """A small figure saying why there is nothing to draw (never a crash)."""
    fig = Figure(figsize=(6, 2), layout="constrained")
    ax = fig.subplots()
    ax.text(0.5, 0.5, message, ha="center", va="center")
    ax.set_axis_off()
    return _save(fig, out_path)


def _in_day(index: pd.DatetimeIndex, day: pd.Timestamp) -> np.ndarray:
    return (index >= day) & (index < day + pd.Timedelta("1D"))


# --- Main run --------------------------------------------------------------


def plot_density(
    df: pd.DataFrame,
    stats: pd.DataFrame,
    window: str,
    value_column: str,
    unit: str,
    title: str,
    out_path: Path,
) -> Path:
    """Draw the cleaned points and the resampled means, save as PNG, return the path.

    ``df`` is the cleaned data (index = UTC time), ``stats`` the output of
    ``mip.resample.resample``. The y axis is logarithmic because the density
    spans more than one order of magnitude.
    """
    days = sorted(df.index.normalize().unique())  # midnight of each day with data
    fig, axes = _day_panels(days)

    # Means are drawn at the centre of their window, not at its start label.
    centres = stats.index + pd.Timedelta(window) / 2
    flagged = df[FLAG_COLUMN] if FLAG_COLUMN in df else pd.Series(False, df.index)

    for ax, day in zip(axes, days, strict=True):
        in_day = _in_day(df.index, day)
        ok = in_day & ~flagged
        bad = in_day & flagged
        ax.plot(
            df.index[ok],
            df[value_column][ok],
            ".",
            ms=2,
            color="0.6",
            label="measurements",
        )
        if bad.any():
            ax.plot(
                df.index[bad],
                df[value_column][bad],
                ".",
                ms=2,
                color="tab:orange",
                label="flagged: quality index outside 0-1",
            )
        in_window = _in_day(centres, day)
        ax.plot(
            centres[in_window],
            stats["mean"][in_window],
            ".-",  # the marker keeps an isolated window (no neighbours) visible
            lw=1.5,
            ms=4,
            color="tab:blue",
            label=f"{window} mean",
        )
        ax.set_yscale("log")
        ax.set_ylabel(f"density [{display_unit(unit)}]")
        _format_day_axis(ax, day)

    axes[-1].set_xlabel("time [UTC]")
    _figure_legend(fig, axes)
    fig.suptitle(f"{title}: {value_column}")
    return _save(fig, out_path)


# --- Comparison run --------------------------------------------------------


def plot_comparison_timeseries(
    mip: pd.Series, crosscal: pd.Series, unit: str, out_path: Path
) -> Path:
    """Both density series over time, overlaid, log scale.

    One panel per day that has cross-calibrated data (the comparison days).
    MIP points outside the cross-calibrated intervals are drawn too, so it is
    visible where a comparison is possible and where it is not.
    """
    days = sorted(crosscal.index.normalize().unique())
    if not days:
        return _empty_plot("no cross-calibrated data", out_path)
    fig, axes = _day_panels(days)
    for ax, day in zip(axes, days, strict=True):
        cc_day = crosscal[_in_day(crosscal.index, day)]
        mip_day = mip[_in_day(mip.index, day)]
        ax.plot(mip_day.index, mip_day, ".", ms=3, color="tab:blue", label="MIP")
        # Cross-cal drawn last, small and semi-transparent, so its coverage
        # shows on top of MIP without hiding it.
        ax.plot(
            cc_day.index,
            cc_day,
            ".",
            ms=1,
            alpha=0.3,
            color="tab:orange",
            rasterized=True,  # ~100,000 points: keep the file small
            label="MIP/LAP cross-calibrated",
        )
        ax.set_yscale("log")
        ax.set_ylabel(f"density [{display_unit(unit)}]")
        _format_day_axis(ax, day)
    axes[-1].set_xlabel("time [UTC]")
    _figure_legend(fig, axes)
    fig.suptitle("MIP and cross-calibrated MIP/LAP density")
    return _save(fig, out_path)


def plot_comparison_ratio(
    windows: pd.DataFrame, points: pd.DataFrame, window: str, out_path: Path
) -> Path:
    """Ratio MIP / cross-calibrated over time, with a line at 1.

    Window ratios are drawn at the centre of their window and joined only
    between consecutive windows (a skipped window breaks the line). Matched
    point ratios are drawn faintly behind. Log y axis, so a factor 2 above or
    below 1 is the same distance.
    """
    days = sorted(windows.index.normalize().unique())
    if not days:
        return _empty_plot("no window to compare", out_path)
    step = pd.Timedelta(window)
    fig, axes = _day_panels(days)
    for ax, day in zip(axes, days, strict=True):
        pts = points[_in_day(points.index, day)]["ratio"].dropna()
        ax.plot(pts.index, pts, ".", ms=1, color="0.7", label="matched points")
        # Full grid of windows for the day: windows not compared become NaN.
        grid = pd.date_range(day, day + pd.Timedelta("1D"), freq=step, inclusive="left")
        ratio = windows["ratio"].reindex(grid)
        ax.plot(
            grid + step / 2,
            ratio,
            ".-",
            ms=4,
            color="tab:blue",
            label=f"{window} windows",
        )
        ax.axhline(1.0, color="black", lw=0.8, label="ratio = 1")
        ax.set_yscale("log")
        ax.set_ylabel("MIP / cross-cal")
        _format_day_axis(ax, day)
    axes[-1].set_xlabel("time [UTC]")
    _figure_legend(fig, axes)
    fig.suptitle("Ratio of MIP to cross-calibrated MIP/LAP density")
    return _save(fig, out_path)


def plot_comparison_scatter(
    windows: pd.DataFrame, points: pd.DataFrame, unit: str, out_path: Path
) -> Path:
    """MIP against cross-calibrated density, log-log, y = x line, by mode.

    Matched points are small and faint; window means are larger markers with
    a black edge. Colour = MIP mode family.
    """
    pairs = points.dropna(subset=["mip", "crosscal"])
    if pairs.empty and windows.empty:
        return _empty_plot("nothing to compare", out_path)
    fig = Figure(figsize=(6, 6), layout="constrained")
    ax = fig.subplots()
    for mode, colour in MODE_COLOURS.items():
        p = pairs[pairs["mode"] == mode]
        if not p.empty:
            ax.plot(
                p["crosscal"],
                p["mip"],
                ".",
                ms=2,
                alpha=0.3,
                color=colour,
                rasterized=True,
                label=f"{mode} matched points",
            )
        w = windows[windows["mode"] == mode]
        if not w.empty:
            ax.plot(
                w["crosscal_mean"],
                w["mip_mean"],
                "o",
                ms=5,
                mfc=colour,
                mec="black",
                mew=0.5,
                label=f"{mode} window means",
            )
    values = pd.concat([pairs["mip"], pairs["crosscal"], windows["mip_mean"]])
    lo, hi = values.min() / 1.5, values.max() * 1.5
    ax.plot([lo, hi], [lo, hi], color="black", lw=0.8, label="y = x")
    ax.set_xscale("log")
    ax.set_yscale("log")
    ax.set_xlim(lo, hi)
    ax.set_ylim(lo, hi)
    ax.set_aspect("equal")
    u = display_unit(unit)
    ax.set_xlabel(f"cross-calibrated MIP/LAP density [{u}]")
    ax.set_ylabel(f"MIP density [{u}]")
    ax.grid(True, which="both", alpha=0.3)
    ax.legend(fontsize=8, loc="upper left")
    fig.suptitle("MIP vs cross-calibrated MIP/LAP density")
    return _save(fig, out_path)
