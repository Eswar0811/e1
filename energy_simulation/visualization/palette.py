"""Color roles for every figure in :mod:`energy_simulation.visualization.plots`.

Values are the validated, colorblind-safe defaults from the workspace's
``dataviz`` design-system skill (light-surface chrome; these are static,
print-oriented publication figures, so only the light mode applies -- there
is no viewer-toggled dark mode for a PNG/PDF in a paper).
"""

from __future__ import annotations

from matplotlib.colors import LinearSegmentedColormap

# Fixed-order categorical palette (CVD-safe adjacent pairs). Assign by
# position, never re-sorted by value -- e.g. noise levels 1..N always get
# CATEGORICAL[0], CATEGORICAL[1], ... in ascending order.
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

# Single-hue sequential ramp (magnitude encoding: histograms, heatmaps).
SEQUENTIAL_BLUE_STEPS: tuple[str, ...] = (
    "#cde2fb",
    "#9ec5f4",
    "#6da7ec",
    "#3987e5",
    "#256abf",
    "#184f95",
    "#0d366b",
)

# Status palette (fixed, never themed) -- used only for authentication tiers,
# which are genuinely good->bad ordinal states, not an arbitrary categorical set.
STATUS = {
    "good": "#0ca30c",
    "warning": "#fab219",
    "serious": "#ec835a",
    "critical": "#d03b3b",
}

# Reliability-class -> status-role color (best -> worst).
RELIABILITY_CLASS_COLORS: dict[str, str] = {
    "highly_reliable": STATUS["good"],
    "reliable": "#6fbf6f",  # lighter tint of "good", keeps 4-tier status distinct from 5-tier data
    "weak": STATUS["warning"],
    "unstable": STATUS["serious"],
    "discarded": STATUS["critical"],
}

# Chart chrome (light surface).
CHART_SURFACE = "#fcfcfb"
INK_PRIMARY = "#0b0b0b"
INK_SECONDARY = "#52514e"
INK_MUTED = "#898781"
GRIDLINE = "#e1e0d9"
AXIS_LINE = "#c3c2b7"


def sequential_blue_cmap(name: str = "energy_sequential_blue") -> LinearSegmentedColormap:
    """Single-hue blue colormap (light->dark) for heatmaps/magnitude encodings."""
    return LinearSegmentedColormap.from_list(name, SEQUENTIAL_BLUE_STEPS)


def categorical(index: int) -> str:
    """Fixed-order categorical color by position (wraps past 8 with a warning-free modulo)."""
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
