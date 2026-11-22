"""Plot electron density over time: raw points and window means, gaps visible.

One panel per UTC day that has data, all panels on the same y scale and the
same 24 h x range, so days can be compared and long gaps between days do not
squeeze the plot. Within a day, empty windows are NaN, which matplotlib draws
as a break in the line: gaps are never bridged.
"""

from pathlib import Path

import matplotlib.dates as mdates
import pandas as pd
from matplotlib.figure import Figure

from mip.clean import FLAG_COLUMN

# How to display PDS3 unit strings on an axis (matplotlib mathtext).
# Only units actually met in our labels are listed; any other unit is shown
# exactly as the label writes it, so nothing is guessed.
DISPLAY_UNITS = {"CM^-3": "cm$^{-3}$"}


def display_unit(pds_unit: str) -> str:
    """Axis-friendly form of a label unit, or the unit unchanged if not listed."""
    return DISPLAY_UNITS.get(pds_unit, pds_unit)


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
    # Figure() instead of pyplot: no global state, and no display needed (CI).
    fig = Figure(figsize=(10, 2.6 * len(days)), layout="constrained")
    axes = fig.subplots(len(days), 1, sharey=True, squeeze=False)[:, 0]

    # Means are drawn at the centre of their window, not at its start label.
    centres = stats.index + pd.Timedelta(window) / 2
    flagged = df[FLAG_COLUMN] if FLAG_COLUMN in df else pd.Series(False, df.index)

    for ax, day in zip(axes, days, strict=True):
        end = day + pd.Timedelta("1D")
        in_day = (df.index >= day) & (df.index < end)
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
        in_window = (centres >= day) & (centres < end)
        ax.plot(
            centres[in_window],
            stats["mean"][in_window],
            ".-",  # the marker keeps an isolated window (no neighbours) visible
            lw=1.5,
            ms=4,
            color="tab:blue",
            label=f"{window} mean",
        )

        ax.set_xlim(day, end)
        ax.set_yscale("log")
        ax.set_ylabel(f"density [{display_unit(unit)}]")
        ax.set_title(day.strftime("%Y-%m-%d"), loc="left", fontsize=9)
        ax.xaxis.set_major_locator(mdates.HourLocator(byhour=range(0, 24, 3)))
        ax.xaxis.set_major_formatter(mdates.DateFormatter("%H:%M"))
        ax.grid(True, which="both", alpha=0.3)

    axes[-1].set_xlabel("time [UTC]")
    # One legend for the figure, gathering entries from every panel
    # (the "flagged" entry may exist on one day only).
    entries: dict[str, object] = {}
    for ax in axes:
        for handle, label in zip(*ax.get_legend_handles_labels(), strict=True):
            entries.setdefault(label, handle)
    fig.legend(entries.values(), entries.keys(), loc="outside lower center", ncols=3)
    fig.suptitle(f"{title}: {value_column}")

    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=150)
    return out_path
