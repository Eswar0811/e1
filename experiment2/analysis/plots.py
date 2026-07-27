"""The 12-figure publication-quality suite for Experiment 2's real hardware captures.

Reuses ``experiment2.plots``'s ``_figure``/``save_figure``/``_COLORS``
helpers directly (not redefined) and, for the two figures whose shape
already matches an existing function exactly (mean energy bar,
per-iteration energy boxplot), calls
:func:`experiment2.plots.plot_energy_bar`/:func:`experiment2.plots.plot_energy_boxplot`
outright instead of reimplementing them. The remaining ten figures are new
(different fields, or a sample-index x-axis rather than elapsed-time, per
this pipeline's own brief) but built on the same helpers.
"""

from __future__ import annotations

import matplotlib

matplotlib.use("Agg")

from pathlib import Path  # noqa: E402

import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

from experiment2.analysis.statistics import PrimitiveStatistics  # noqa: E402
from experiment2.plots import _COLORS, _figure, save_figure  # noqa: E402
from experiment2.config import PlotsConfig  # noqa: E402
from experiment2.plots import plot_energy_bar, plot_energy_boxplot  # noqa: E402,F401 -- re-exported for pipeline reuse

_PRIMITIVE_ORDER = ("idle", "puf", "ascon", "ecdh")


def _ordered(captures: dict[str, pd.DataFrame]) -> list[str]:
    return [p for p in _PRIMITIVE_ORDER if p in captures]


def _stats_by_primitive(stats: list[PrimitiveStatistics]) -> dict[str, PrimitiveStatistics]:
    return {s.primitive: s for s in stats}


def _bar_with_labels(
    primitives: list[str], means: list[float], stds: list[float], ylabel: str, title: str, config: PlotsConfig
) -> tuple[plt.Figure, plt.Axes]:
    fig, ax = _figure(config)
    colors = [_COLORS.get(p, "#1f77b4") for p in primitives]
    bars = ax.bar(primitives, means, yerr=stds, color=colors, capsize=4)
    for bar, mean in zip(bars, means, strict=True):
        ax.annotate(
            f"{mean:.4g}",
            xy=(bar.get_x() + bar.get_width() / 2, bar.get_height()),
            xytext=(0, 4),
            textcoords="offset points",
            ha="center",
            va="bottom",
            fontsize=9,
        )
    ax.set_xlabel("Primitive")
    ax.set_ylabel(ylabel)
    ax.set_title(title)
    return fig, ax


def plot_execution_time_bar(stats: list[PrimitiveStatistics], path_stem: Path, config: PlotsConfig) -> list[Path]:
    """Mean execution time (latency) per primitive, with std-dev error bars
    and the mean value labeled above each bar."""
    by_primitive = _stats_by_primitive(stats)
    primitives = [p for p in _PRIMITIVE_ORDER if p in by_primitive]
    means = [by_primitive[p].fields["latency"].mean for p in primitives]
    stds = [by_primitive[p].fields["latency"].std for p in primitives]
    fig, ax = _bar_with_labels(
        [p.capitalize() if p != "idle" else "Idle" for p in primitives],
        means,
        stds,
        "Mean execution time (s)",
        "Mean execution time per primitive",
        config,
    )
    return save_figure(fig, path_stem, config)


def plot_sample_count(stats: list[PrimitiveStatistics], path_stem: Path, config: PlotsConfig) -> list[Path]:
    """Number of real benchmark samples collected per primitive."""
    by_primitive = _stats_by_primitive(stats)
    primitives = [p for p in _PRIMITIVE_ORDER if p in by_primitive]
    counts = [by_primitive[p].n for p in primitives]
    fig, ax = _figure(config)
    colors = [_COLORS.get(p, "#1f77b4") for p in primitives]
    bars = ax.bar(primitives, counts, color=colors)
    for bar, count in zip(bars, counts, strict=True):
        ax.annotate(
            str(count),
            xy=(bar.get_x() + bar.get_width() / 2, bar.get_height()),
            xytext=(0, 4),
            textcoords="offset points",
            ha="center",
            va="bottom",
            fontsize=9,
        )
    ax.set_xlabel("Primitive")
    ax.set_ylabel("Sample count")
    ax.set_title("Benchmark sample count per primitive")
    return save_figure(fig, path_stem, config)


def _boxplot(
    captures: dict[str, pd.DataFrame], column: str, ylabel: str, title: str, path_stem: Path, config: PlotsConfig
) -> list[Path]:
    fig, ax = _figure(config)
    primitives = _ordered(captures)
    data = [captures[p][column].to_numpy() for p in primitives]
    if data:
        ax.boxplot(data, tick_labels=primitives, showmeans=True)
    ax.set_xlabel("Primitive")
    ax.set_ylabel(ylabel)
    ax.set_title(title)
    return save_figure(fig, path_stem, config)


def plot_current_boxplot(captures: dict[str, pd.DataFrame], path_stem: Path, config: PlotsConfig) -> list[Path]:
    return _boxplot(captures, "current", "Current (A)", "Current distribution per primitive", path_stem, config)


def plot_power_boxplot(captures: dict[str, pd.DataFrame], path_stem: Path, config: PlotsConfig) -> list[Path]:
    return _boxplot(captures, "power", "Power (W)", "Power distribution per primitive", path_stem, config)


def plot_latency_boxplot(captures: dict[str, pd.DataFrame], path_stem: Path, config: PlotsConfig) -> list[Path]:
    return _boxplot(
        captures, "duration", "Execution time (s)", "Execution time distribution per primitive", path_stem, config
    )


def _over_samples(
    captures: dict[str, pd.DataFrame], column: str, ylabel: str, title: str, path_stem: Path, config: PlotsConfig
) -> list[Path]:
    fig, ax = _figure(config)
    for primitive in _ordered(captures):
        df = captures[primitive]
        ax.plot(
            range(len(df)), df[column], label=primitive, color=_COLORS.get(primitive), linewidth=1.0, alpha=0.8
        )
    ax.set_xlabel("Sample index")
    ax.set_ylabel(ylabel)
    ax.set_title(title)
    ax.legend()
    return save_figure(fig, path_stem, config)


def plot_voltage_over_samples(captures: dict[str, pd.DataFrame], path_stem: Path, config: PlotsConfig) -> list[Path]:
    return _over_samples(captures, "voltage", "Voltage (V)", "Voltage stability over samples", path_stem, config)


def plot_current_over_samples(captures: dict[str, pd.DataFrame], path_stem: Path, config: PlotsConfig) -> list[Path]:
    return _over_samples(captures, "current", "Current (A)", "Current over samples", path_stem, config)


def plot_power_over_samples(captures: dict[str, pd.DataFrame], path_stem: Path, config: PlotsConfig) -> list[Path]:
    return _over_samples(captures, "power", "Power (W)", "Power over samples", path_stem, config)


def plot_latency_vs_energy(captures: dict[str, pd.DataFrame], path_stem: Path, config: PlotsConfig) -> list[Path]:
    """Per-sample latency vs. energy scatter, one color per primitive."""
    fig, ax = _figure(config)
    for primitive in _ordered(captures):
        df = captures[primitive]
        ax.scatter(
            df["duration"], df["energy"], s=10, alpha=0.5, color=_COLORS.get(primitive), label=primitive
        )
    ax.set_xlabel("Execution time (s)")
    ax.set_ylabel("Energy (J)")
    ax.set_xscale("log")
    ax.set_yscale("log")
    ax.set_title("Latency vs. energy")
    ax.legend()
    return save_figure(fig, path_stem, config)


def plot_energy_contribution_pie(stats: list[PrimitiveStatistics], path_stem: Path, config: PlotsConfig) -> list[Path]:
    """Mean-energy contribution share per primitive.

    ECDH's real measured energy is ~4 orders of magnitude above idle/PUF/
    ASCON's, so on-wedge labels for the minority slices would overlap
    unreadably (their wedges are a fraction of a degree wide). Percentages
    are put in a legend instead -- readable regardless of how thin a slice
    is -- rather than dropping or rounding away the smaller primitives.
    """
    by_primitive = _stats_by_primitive(stats)
    primitives = [p for p in _PRIMITIVE_ORDER if p in by_primitive]
    means = [by_primitive[p].fields["energy"].mean for p in primitives]
    total = sum(means)

    fig, ax = _figure(config)
    colors = [_COLORS.get(p, "#1f77b4") for p in primitives]
    wedges, _ = ax.pie(means, colors=colors, startangle=90)
    legend_labels = [f"{p} -- {mean:.4g} J ({mean / total:.2%})" for p, mean in zip(primitives, means, strict=True)]
    ax.legend(wedges, legend_labels, title="Primitive", loc="center left", bbox_to_anchor=(1.0, 0.5))
    ax.set_title("Mean energy contribution per primitive")
    ax.axis("equal")
    return save_figure(fig, path_stem, config)


def save_all_plots(
    captures: dict[str, pd.DataFrame], stats: list[PrimitiveStatistics], plots_dir: Path, config: PlotsConfig
) -> list[Path]:
    """Render the full 12-figure suite into ``plots_dir``."""
    summary_df = pd.DataFrame(
        [
            {
                "primitive": s.primitive,
                "energy_j_mean": s.fields["energy"].mean,
                "energy_j_std": s.fields["energy"].std,
            }
            for s in stats
        ]
    )

    written: list[Path] = []
    written += plot_execution_time_bar(stats, plots_dir / "execution_time_bar", config)
    written += plot_energy_bar(summary_df, plots_dir / "energy_bar", config)
    written += plot_current_boxplot(captures, plots_dir / "current_boxplot", config)
    written += plot_power_boxplot(captures, plots_dir / "power_boxplot", config)
    written += plot_latency_boxplot(captures, plots_dir / "latency_boxplot", config)
    written += plot_energy_boxplot(captures, plots_dir / "energy_boxplot", config)
    written += plot_voltage_over_samples(captures, plots_dir / "voltage_over_samples", config)
    written += plot_current_over_samples(captures, plots_dir / "current_over_samples", config)
    written += plot_power_over_samples(captures, plots_dir / "power_over_samples", config)
    written += plot_latency_vs_energy(captures, plots_dir / "latency_vs_energy", config)
    written += plot_sample_count(stats, plots_dir / "sample_count", config)
    written += plot_energy_contribution_pie(stats, plots_dir / "energy_contribution_pie", config)
    return written
