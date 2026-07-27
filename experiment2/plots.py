"""Experiment 2 -- required figure suite (matplotlib only, no seaborn).

Each ``plot_*`` function takes its data, an output path *stem* (no
extension), and a :class:`~experiment2.config.PlotsConfig`, and returns the
list of files written (one per configured format). Figures never call
``plt.show()`` -- this module is for batch, file-based rendering (CLI, CI).
"""

from __future__ import annotations

import matplotlib

matplotlib.use("Agg")

from pathlib import Path  # noqa: E402

import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

from experiment2.config import Experiment2Config, PlotsConfig, resolve_path  # noqa: E402

#: Fixed per-primitive colors so the same primitive reads consistently across figures.
_COLORS = {"idle": "#9e9e9e", "puf": "#1f77b4", "ascon": "#ff7f0e", "ecdh": "#2ca02c"}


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


def plot_energy_bar(summary_df: pd.DataFrame, path_stem: Path, config: PlotsConfig) -> list[Path]:
    """Mean energy per primitive, with std-dev error bars."""
    fig, ax = _figure(config)
    colors = [_COLORS.get(p, "#1f77b4") for p in summary_df["primitive"]]
    ax.bar(
        summary_df["primitive"], summary_df["energy_j_mean"], yerr=summary_df["energy_j_std"], color=colors, capsize=4
    )
    ax.set_xlabel("Primitive")
    ax.set_ylabel("Mean energy (J)")
    ax.set_title("Mean energy per primitive")
    return save_figure(fig, path_stem, config)


def plot_energy_boxplot(per_primitive: dict[str, pd.DataFrame], path_stem: Path, config: PlotsConfig) -> list[Path]:
    """Per-iteration energy distribution per primitive."""
    fig, ax = _figure(config)
    labels = [name for name, df in per_primitive.items() if not df.empty]
    data = [per_primitive[name]["energy"].to_numpy() for name in labels]
    if data:
        ax.boxplot(data, tick_labels=labels, showmeans=True)
    ax.set_xlabel("Primitive")
    ax.set_ylabel("Energy per iteration (J)")
    ax.set_title("Energy distribution per primitive")
    return save_figure(fig, path_stem, config)


def plot_current_vs_time(per_primitive: dict[str, pd.DataFrame], path_stem: Path, config: PlotsConfig) -> list[Path]:
    """Per-iteration mean current, in iteration (proxy-time) order."""
    fig, ax = _figure(config)
    for primitive, df in per_primitive.items():
        if df.empty:
            continue
        t = df["timestamp"] - df["timestamp"].iloc[0]
        ax.plot(t, df["current"], label=primitive, color=_COLORS.get(primitive), linewidth=1.0, alpha=0.8)
    ax.set_xlabel("Time since first iteration (s)")
    ax.set_ylabel("Current (A)")
    ax.set_title("Current vs. time")
    ax.legend()
    return save_figure(fig, path_stem, config)


def plot_power_vs_time(per_primitive: dict[str, pd.DataFrame], path_stem: Path, config: PlotsConfig) -> list[Path]:
    """Per-iteration mean power, in iteration (proxy-time) order."""
    fig, ax = _figure(config)
    for primitive, df in per_primitive.items():
        if df.empty:
            continue
        t = df["timestamp"] - df["timestamp"].iloc[0]
        ax.plot(t, df["power"], label=primitive, color=_COLORS.get(primitive), linewidth=1.0, alpha=0.8)
    ax.set_xlabel("Time since first iteration (s)")
    ax.set_ylabel("Power (W)")
    ax.set_title("Power vs. time")
    ax.legend()
    return save_figure(fig, path_stem, config)


def save_all_plots(config: Experiment2Config, primitives: list[str] | None = None) -> list[Path]:
    """Load every primitive's results CSV (+ ``summary.csv``) and render the full figure suite."""
    results_dir = resolve_path(Path(config.output.results_dir))
    targets = primitives if primitives is not None else ["puf", "ascon", "ecdh"]
    plots_dir = resolve_path(Path(config.output.plots_dir))

    per_primitive = {
        primitive: (
            pd.read_csv(results_dir / f"{primitive}.csv")
            if (results_dir / f"{primitive}.csv").exists()
            else pd.DataFrame()
        )
        for primitive in targets
    }
    summary_path = results_dir / "summary.csv"
    summary_df = pd.read_csv(summary_path) if summary_path.exists() else pd.DataFrame()

    written: list[Path] = []
    if not summary_df.empty:
        written += plot_energy_bar(summary_df, plots_dir / "energy_bar", config.plots)
    written += plot_energy_boxplot(per_primitive, plots_dir / "energy_boxplot", config.plots)
    written += plot_current_vs_time(per_primitive, plots_dir / "current_vs_time", config.plots)
    written += plot_power_vs_time(per_primitive, plots_dir / "power_vs_time", config.plots)
    return written
