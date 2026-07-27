"""Color roles for every figure in :mod:`rf_pipeline.visualization.plots`.

Same validated, colorblind-safe defaults as ``puf_simulation.visualization.palette``
(kept as a self-contained copy so ``rf_pipeline`` doesn't depend on a
sibling package) — light-surface chrome; these are static, print-oriented
publication figures, so only the light mode applies.
"""

from __future__ import annotations

from matplotlib.colors import LinearSegmentedColormap

# Fixed-order categorical palette (CVD-safe adjacent pairs). Assign by
# position, never re-sorted by value.
CATEGORICAL: tuple[str, ...] = (
    "#2a78d6",  # 1 blue
    "#008300",  # 2 green
    "#e87ba4",  # 3 magenta
    "#eda100",  # 4 yellow
    "#1baf7a",  # 5 aqua
    "#eb6834",  # 6 orange
    "#4a3aa7",  # 7 violet
    "#e34948",  # 8 red
)

# Single-hue sequential ramp (magnitude encoding: spectrograms, heatmaps).
SEQUENTIAL_BLUE_STEPS: tuple[str, ...] = (
    "#cde2fb",
    "#9ec5f4",
    "#6da7ec",
    "#3987e5",
    "#256abf",
    "#184f95",
    "#0d366b",
)

# Chart chrome (light surface).
CHART_SURFACE = "#fcfcfb"
INK_PRIMARY = "#0b0b0b"
INK_SECONDARY = "#52514e"
INK_MUTED = "#898781"
GRIDLINE = "#e1e0d9"
AXIS_LINE = "#c3c2b7"


def sequential_blue_cmap(name: str = "rf_sequential_blue") -> LinearSegmentedColormap:
    """Single-hue blue colormap (light->dark) for spectrograms/heatmaps."""
    return LinearSegmentedColormap.from_list(name, SEQUENTIAL_BLUE_STEPS)


def categorical(index: int) -> str:
    """Fixed-order categorical color by position (wraps past 8)."""
    return CATEGORICAL[index % len(CATEGORICAL)]


def apply_chrome(ax) -> None:  # noqa: ANN001 -- matplotlib Axes, kept untyped to avoid a hard mpl-stubs dep
    """Recessive grid/spines/ticks in the workspace's chart-chrome roles."""
    ax.set_facecolor(CHART_SURFACE)
    ax.grid(True, color=GRIDLINE, linewidth=0.8, zorder=0)
    ax.set_axisbelow(True)
    for spine_name in ("top", "right"):
        ax.spines[spine_name].set_visible(False)
    for spine_name in ("left", "bottom"):
        ax.spines[spine_name].set_color(AXIS_LINE)
    ax.tick_params(colors=INK_SECONDARY, labelcolor=INK_SECONDARY)
    ax.title.set_color(INK_PRIMARY)
    ax.xaxis.label.set_color(INK_SECONDARY)
    ax.yaxis.label.set_color(INK_SECONDARY)
