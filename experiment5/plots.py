"""Experiment 5 -- required figure suite (matplotlib only, no seaborn).

Each ``plot_*`` function takes its data, an output path *stem* (no
extension), and a :class:`~experiment5.config.PlotsConfig`, and returns
the list of files written (one per configured format).
"""

from __future__ import annotations

import matplotlib

matplotlib.use("Agg")

from pathlib import Path  # noqa: E402

import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

from experiment5.config import Experiment5Config, PlotsConfig, resolve_path  # noqa: E402
from experiment5.models import ThresholdSet  # noqa: E402

_BER_COLOR = "#d62728"
_RF_COLOR = "#1f77b4"
_VOLTAGE_COLOR = "#2ca02c"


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


def plot_ber_vs_voltage(summary_df: pd.DataFrame, path_stem: Path, config: PlotsConfig) -> list[Path]:
    fig, ax = _figure(config)
    ax.errorbar(
        summary_df["nominal_voltage_v"],
        summary_df["ber_mean"],
        yerr=summary_df["ber_std"],
        marker="o",
        color=_BER_COLOR,
        ecolor=_BER_COLOR,
        capsize=4,
        linewidth=2,
    )
    ax.invert_xaxis()
    ax.set_xlabel("Supply voltage (V)")
    ax.set_ylabel("Mean intra-device BER")
    ax.set_title("PUF bit error rate vs. supply voltage")
    return save_figure(fig, path_stem, config)


def plot_confidence_vs_voltage(summary_df: pd.DataFrame, path_stem: Path, config: PlotsConfig) -> list[Path]:
    fig, ax = _figure(config)
    ax.errorbar(
        summary_df["nominal_voltage_v"],
        summary_df["rf_confidence_mean"],
        yerr=summary_df["rf_confidence_std"],
        marker="o",
        color=_RF_COLOR,
        ecolor=_RF_COLOR,
        capsize=4,
        linewidth=2,
    )
    ax.invert_xaxis()
    ax.set_xlabel("Supply voltage (V)")
    ax.set_ylabel("Mean RF fingerprint confidence")
    ax.set_title("RF confidence vs. supply voltage")
    return save_figure(fig, path_stem, config)


def plot_combined(summary_df: pd.DataFrame, path_stem: Path, config: PlotsConfig) -> list[Path]:
    """BER and RF confidence vs. voltage, on twin y-axes."""
    fig, ax_ber = _figure(config)
    ax_rf = ax_ber.twinx()

    ax_ber.plot(summary_df["nominal_voltage_v"], summary_df["ber_mean"], marker="o", color=_BER_COLOR, label="BER")
    ax_rf.plot(
        summary_df["nominal_voltage_v"],
        summary_df["rf_confidence_mean"],
        marker="s",
        color=_RF_COLOR,
        label="RF confidence",
    )

    ax_ber.invert_xaxis()
    ax_ber.set_xlabel("Supply voltage (V)")
    ax_ber.set_ylabel("Mean BER", color=_BER_COLOR)
    ax_ber.tick_params(axis="y", labelcolor=_BER_COLOR)
    ax_rf.set_ylabel("Mean RF confidence", color=_RF_COLOR)
    ax_rf.tick_params(axis="y", labelcolor=_RF_COLOR)
    ax_ber.set_title("Anchor stability: BER and RF confidence vs. voltage")

    lines = ax_ber.get_lines() + ax_rf.get_lines()
    labels: list[str] = [str(line.get_label()) for line in lines]
    ax_ber.legend(lines, labels, loc="center left")
    return save_figure(fig, path_stem, config)


def plot_voltage_histogram(measurements_df: pd.DataFrame, path_stem: Path, config: PlotsConfig) -> list[Path]:
    """Histogram of every measured voltage sample (ripple/noise around each target)."""
    fig, ax = _figure(config)
    ax.hist(measurements_df["voltage_v"], bins=30, color=_VOLTAGE_COLOR, edgecolor="white")
    ax.set_xlabel("Measured voltage (V)")
    ax.set_ylabel("Capture count")
    ax.set_title("Measured voltage distribution (all captures)")
    return save_figure(fig, path_stem, config)


def plot_thresholds(
    summary_df: pd.DataFrame, thresholds: ThresholdSet, path_stem: Path, config: PlotsConfig
) -> list[Path]:
    """BER/RF-confidence curves with the derived FULL/NORMAL thresholds overlaid."""
    fig, (ax_ber, ax_rf) = plt.subplots(
        2, 1, figsize=(config.figure_width_in, config.figure_height_in * 1.4), sharex=True
    )

    ax_ber.plot(summary_df["nominal_voltage_v"], summary_df["ber_mean"], marker="o", color=_BER_COLOR)
    ax_ber.axhline(thresholds.ber_threshold_normal, color=_BER_COLOR, linestyle="--", linewidth=1, label="normal bar")
    ax_ber.axhline(thresholds.ber_threshold_full, color=_BER_COLOR, linestyle=":", linewidth=1, label="full bar")
    ax_ber.set_ylabel("Mean BER")
    ax_ber.set_title(f"Derived thresholds ({thresholds.method})")
    ax_ber.legend()

    ax_rf.plot(summary_df["nominal_voltage_v"], summary_df["rf_confidence_mean"], marker="o", color=_RF_COLOR)
    ax_rf.axhline(thresholds.rf_threshold_normal, color=_RF_COLOR, linestyle="--", linewidth=1, label="normal bar")
    ax_rf.axhline(thresholds.rf_threshold_full, color=_RF_COLOR, linestyle=":", linewidth=1, label="full bar")
    ax_rf.invert_xaxis()
    ax_rf.set_xlabel("Supply voltage (V)")
    ax_rf.set_ylabel("Mean RF confidence")
    ax_rf.legend()

    return save_figure(fig, path_stem, config)


def plot_boxplot(measurements_df: pd.DataFrame, path_stem: Path, config: PlotsConfig) -> list[Path]:
    """Per-voltage BER distribution boxplot."""
    fig, ax = _figure(config)
    voltages = sorted(
        measurements_df["voltage_label"].unique(),
        key=lambda label: -measurements_df.loc[measurements_df["voltage_label"] == label, "voltage_v"].mean(),
    )
    data = [measurements_df.loc[measurements_df["voltage_label"] == label, "ber"].to_numpy() for label in voltages]
    if data:
        ax.boxplot(data, tick_labels=voltages, showmeans=True)
    ax.set_xlabel("Voltage")
    ax.set_ylabel("BER per capture")
    ax.set_title("BER distribution per voltage")
    return save_figure(fig, path_stem, config)


def save_all_plots(
    config: Experiment5Config, measurements_df: pd.DataFrame, summary_df: pd.DataFrame, thresholds: ThresholdSet
) -> list[Path]:
    """Render the full required figure suite from already-computed analysis tables."""
    plots_dir = resolve_path(Path(config.output.plots_dir))
    written: list[Path] = []
    written += plot_ber_vs_voltage(summary_df, plots_dir / "ber_vs_voltage", config.plots)
    written += plot_confidence_vs_voltage(summary_df, plots_dir / "confidence_vs_voltage", config.plots)
    written += plot_combined(summary_df, plots_dir / "combined_plot", config.plots)
    written += plot_voltage_histogram(measurements_df, plots_dir / "voltage_histogram", config.plots)
    written += plot_thresholds(summary_df, thresholds, plots_dir / "thresholds", config.plots)
    written += plot_boxplot(measurements_df, plots_dir / "boxplot", config.plots)
    return written
