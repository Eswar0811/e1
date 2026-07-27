"""Experiment 4 -- required figure suite (matplotlib only, no seaborn).

Mirrors ``experiment5.plots``'s convention exactly: each ``plot_*`` function
takes its data, an output path *stem* (no extension), and a
:class:`~experiment4.config.PlotsConfig`, and returns the list of files
written (one per configured format).
"""

from __future__ import annotations

import matplotlib

matplotlib.use("Agg")

from pathlib import Path  # noqa: E402

import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

from experiment4.config import Experiment4Config, PlotsConfig, resolve_path  # noqa: E402

_MODE_COLORS = {"FULL": "#1f77b4", "NORMAL": "#2ca02c", "LIGHT": "#d62728"}
_MODE_ORDER = ["FULL", "NORMAL", "LIGHT"]


def _figure(config: PlotsConfig) -> tuple[plt.Figure, plt.Axes]:
    return plt.subplots(figsize=(config.figure_width_in, config.figure_height_in))


def save_figure(fig: plt.Figure, path_stem: Path, config: PlotsConfig) -> list[Path]:
    path_stem = Path(path_stem)
    path_stem.parent.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    for fmt in config.formats:
        out = path_stem.with_suffix(f".{fmt}")
        fig.savefig(out, dpi=config.dpi, format=fmt, bbox_inches="tight")
        written.append(out)
    plt.close(fig)
    return written


def _present_modes(df: pd.DataFrame) -> list[str]:
    return [m for m in _MODE_ORDER if m in set(df["Mode"])]


def plot_latency_vs_voltage(results_df: pd.DataFrame, path_stem: Path, config: PlotsConfig) -> list[Path]:
    fig, ax = _figure(config)
    for mode in _present_modes(results_df):
        sub = results_df[results_df["Mode"] == mode]
        ax.scatter(sub["Voltage"], sub["Latency_ms"], s=12, alpha=0.6, color=_MODE_COLORS[mode], label=mode)
    ax.set_xlabel("Bus voltage (V)")
    ax.set_ylabel("Authentication latency (ms)")
    ax.set_title("Latency vs. voltage, per mode")
    ax.legend()
    return save_figure(fig, path_stem, config)


def plot_energy_vs_voltage(results_df: pd.DataFrame, path_stem: Path, config: PlotsConfig) -> list[Path]:
    fig, ax = _figure(config)
    for mode in _present_modes(results_df):
        sub = results_df[results_df["Mode"] == mode]
        ax.scatter(sub["Voltage"], sub["Energy_uJ"], s=12, alpha=0.6, color=_MODE_COLORS[mode], label=mode)
    ax.set_xlabel("Bus voltage (V)")
    ax.set_ylabel("Energy per packet (µJ)")
    ax.set_yscale("log")
    ax.set_title("Energy vs. voltage, per mode")
    ax.legend()
    return save_figure(fig, path_stem, config)


def plot_mode_distribution(results_df: pd.DataFrame, path_stem: Path, config: PlotsConfig) -> list[Path]:
    fig, ax = _figure(config)
    counts = results_df["Mode"].value_counts()
    modes = [m for m in _MODE_ORDER if m in counts.index]
    values = [int(counts[m]) for m in modes]
    ax.bar(modes, values, color=[_MODE_COLORS[m] for m in modes])
    ax.set_xlabel("Authentication mode")
    ax.set_ylabel("Packet count")
    ax.set_title("Authentication mode distribution")
    return save_figure(fig, path_stem, config)


def plot_power_per_mode(results_df: pd.DataFrame, path_stem: Path, config: PlotsConfig) -> list[Path]:
    fig, ax = _figure(config)
    modes = _present_modes(results_df)
    data = [results_df.loc[results_df["Mode"] == m, "Power"].to_numpy() for m in modes]
    if data:
        ax.boxplot(data, tick_labels=modes, showmeans=True)
    ax.set_xlabel("Authentication mode")
    ax.set_ylabel("Power (W)")
    ax.set_title("Power consumption per mode")
    return save_figure(fig, path_stem, config)


def plot_success_rate_per_mode(summary_df: pd.DataFrame, path_stem: Path, config: PlotsConfig) -> list[Path]:
    fig, ax = _figure(config)
    modes = [m for m in _MODE_ORDER if m in set(summary_df["mode"])]
    ordered = summary_df.set_index("mode").loc[modes]
    ax.bar(modes, ordered["success_rate"] * 100.0, color=[_MODE_COLORS[m] for m in modes])
    ax.set_xlabel("Authentication mode")
    ax.set_ylabel("Authentication success rate (%)")
    ax.set_ylim(0, 105)
    ax.set_title("Authentication success rate per mode")
    return save_figure(fig, path_stem, config)


def plot_voltage_timeline(results_df: pd.DataFrame, path_stem: Path, config: PlotsConfig) -> list[Path]:
    fig, ax = _figure(config)
    ordered = results_df.sort_values("Timestamp").reset_index(drop=True)
    ax.plot(ordered.index, ordered["Voltage"], color="#7f7f7f", linewidth=1, zorder=1)
    for mode in _present_modes(ordered):
        sub = ordered[ordered["Mode"] == mode]
        ax.scatter(sub.index, sub["Voltage"], s=8, color=_MODE_COLORS[mode], label=mode, zorder=2)
    ax.set_xlabel("Packet index (chronological)")
    ax.set_ylabel("Bus voltage (V)")
    ax.set_title("Voltage timeline, colored by selected mode")
    ax.legend()
    return save_figure(fig, path_stem, config)


def save_all_plots(config: Experiment4Config, results_df: pd.DataFrame, summary_df: pd.DataFrame) -> list[Path]:
    """Render the full required figure suite from already-computed tables."""
    plots_dir = resolve_path(Path(config.output.plot_directory))
    written: list[Path] = []
    written += plot_latency_vs_voltage(results_df, plots_dir / "latency_vs_voltage", config.plots)
    written += plot_energy_vs_voltage(results_df, plots_dir / "energy_vs_voltage", config.plots)
    written += plot_mode_distribution(results_df, plots_dir / "mode_distribution", config.plots)
    written += plot_power_per_mode(results_df, plots_dir / "power_per_mode", config.plots)
    written += plot_success_rate_per_mode(summary_df, plots_dir / "success_rate_per_mode", config.plots)
    written += plot_voltage_timeline(results_df, plots_dir / "voltage_timeline", config.plots)
    return written
