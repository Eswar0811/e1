"""20 publication figures for the 24h simulation.

Four are imported directly from :mod:`experiment4.analysis_full`
(``plot_primitive_energy_breakdown``, ``plot_security_energy_tradeoff``,
``plot_security_latency_tradeoff``) plus ``compute_mode_metrics`` that feeds
the latter two -- all take generic ``df``/``metrics`` frames whose columns
(``Mode``, ``Latency_ms``, ``Energy_uJ``, ``Success``) this module's packet
log deliberately keeps compatible with, so those functions work unmodified.
The confusion matrix is **not** reused from there (see
:mod:`experiment4.sim24h.attack_stats`'s docstring for why); everything else
here is genuinely new time-series/hourly content that ``analyze-full``'s
static per-mode-block run has no equivalent of.

Every figure is saved via ``analysis_full.save_figure``/``_figure`` (same
matplotlib ``Agg`` backend, same PNG+PDF@300dpi publication convention).
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from experiment4.analysis_full import (
    _MODE_COLORS,
    _MODE_ORDER,
    _figure,
    compute_mode_metrics,
    plot_primitive_energy_breakdown,
    plot_security_energy_tradeoff,
    plot_security_latency_tradeoff,
    save_figure,
)
from experiment4.sim24h.attack_stats import compute_confusion_matrix

_ATTACK_COLORS = {"Normal": "#7f7f7f", "Forgery": "#d62728", "Replay": "#9467bd", "Tampering": "#ff7f0e"}
_MODE_LEVEL = {"LIGHT": 0, "NORMAL": 1, "FULL": 2}

__all__ = [
    "plot_battery_energy_vs_time",
    "plot_harvested_vs_time",
    "plot_consumed_vs_time",
    "plot_energy_balance",
    "plot_mode_timeline",
    "plot_hourly_success_rate",
    "plot_hourly_energy_consumption",
    "plot_mode_utilization_pie",
    "plot_attack_detection_hourly",
    "plot_latency_vs_time",
    "plot_energy_vs_time",
    "plot_battery_vs_mode",
    "plot_security_energy_tradeoff",
    "plot_security_latency_tradeoff",
    "plot_primitive_energy_breakdown",
    "plot_mode_transitions",
    "plot_battery_percentage",
    "plot_packet_timeline",
    "plot_confusion_matrix",
    "plot_system_overview_timeline",
    "compute_mode_metrics",
]


def _hours(df: pd.DataFrame) -> pd.Series:
    return df["Timestamp"] / 3600.0


# -------------------------------------------------------------------- #
# Figure 1 -- Remaining Battery Energy
# -------------------------------------------------------------------- #
def plot_battery_energy_vs_time(df: pd.DataFrame, path_stem: Path, config) -> list[Path]:
    fig, ax = _figure(config)
    for node_id in sorted(df["Node"].unique()):
        sub = df[df["Node"] == node_id].sort_values("Timestamp")
        ax.plot(_hours(sub), sub["BatteryRemaining_J"], label=f"Node {node_id}", linewidth=1.2)
    ax.set_xlabel("Time (h)")
    ax.set_ylabel("Remaining battery energy (J)")
    ax.set_title("Remaining battery energy over 24h")
    ax.legend()
    return save_figure(fig, path_stem, config)


# -------------------------------------------------------------------- #
# Figure 2/3/4 -- Harvested / Consumed / Balance (hourly)
# -------------------------------------------------------------------- #
def plot_harvested_vs_time(hourly: pd.DataFrame, path_stem: Path, config) -> list[Path]:
    fig, ax = _figure(config)
    ax.plot(hourly["hour"], hourly["energy_harvested_uj"] / 1e6, marker="o", color="#2ca02c")
    ax.set_xlabel("Hour of day")
    ax.set_ylabel("Harvested energy (J)")
    ax.set_title("Network harvested energy per hour")
    return save_figure(fig, path_stem, config)


def plot_consumed_vs_time(hourly: pd.DataFrame, path_stem: Path, config) -> list[Path]:
    fig, ax = _figure(config)
    ax.plot(hourly["hour"], hourly["energy_consumed_uj"] / 1e6, marker="o", color="#d62728")
    ax.set_xlabel("Hour of day")
    ax.set_ylabel("Consumed energy (J)")
    ax.set_title("Network consumed (authentication) energy per hour")
    return save_figure(fig, path_stem, config)


def plot_energy_balance(hourly: pd.DataFrame, path_stem: Path, config) -> list[Path]:
    fig, ax = _figure(config)
    ax.plot(hourly["hour"], hourly["energy_harvested_uj"] / 1e6, label="Harvested", color="#2ca02c")
    ax.plot(hourly["hour"], hourly["energy_consumed_uj"] / 1e6, label="Consumed", color="#d62728")
    ax2 = ax.twinx()
    ax2.plot(
        hourly["hour"],
        hourly["battery_remaining_pct"],
        label="Battery remaining (%)",
        color="#1f77b4",
        linestyle="--",
    )
    ax.set_xlabel("Hour of day")
    ax.set_ylabel("Energy (J)")
    ax2.set_ylabel("Battery remaining (%)")
    ax.set_title("Net energy balance: harvested vs. consumed vs. remaining")
    lines1, labels1 = ax.get_legend_handles_labels()
    lines2, labels2 = ax2.get_legend_handles_labels()
    ax.legend(lines1 + lines2, labels1 + labels2, loc="upper right")
    return save_figure(fig, path_stem, config)


# -------------------------------------------------------------------- #
# Figure 5 -- Authentication Mode Timeline
# -------------------------------------------------------------------- #
def plot_mode_timeline(df: pd.DataFrame, path_stem: Path, config) -> list[Path]:
    ordered = df.sort_values("Timestamp")
    levels = ordered["Mode"].map(_MODE_LEVEL)
    fig, ax = _figure(config)
    ax.step(_hours(ordered), levels, where="post", color="#1f77b4")
    ax.set_yticks(list(_MODE_LEVEL.values()))
    ax.set_yticklabels(list(_MODE_LEVEL.keys()))
    ax.set_xlabel("Time (h)")
    ax.set_ylabel("Authentication mode")
    ax.set_title("Authentication mode timeline")
    return save_figure(fig, path_stem, config)


# -------------------------------------------------------------------- #
# Figure 6/7 -- Hourly success / energy bars
# -------------------------------------------------------------------- #
def plot_hourly_success_rate(hourly: pd.DataFrame, path_stem: Path, config) -> list[Path]:
    fig, ax = _figure(config)
    ax.bar(hourly["hour"], hourly["success_rate_pct"], color="#1f77b4")
    ax.set_xlabel("Hour of day")
    ax.set_ylabel("Authentication success rate (%)")
    ax.set_title("Hourly authentication success rate")
    return save_figure(fig, path_stem, config)


def plot_hourly_energy_consumption(hourly: pd.DataFrame, path_stem: Path, config) -> list[Path]:
    fig, ax = _figure(config)
    ax.bar(hourly["hour"], hourly["energy_consumed_uj"] / 1e6, color="#d62728")
    ax.set_xlabel("Hour of day")
    ax.set_ylabel("Energy consumed (J)")
    ax.set_title("Hourly energy consumption")
    return save_figure(fig, path_stem, config)


# -------------------------------------------------------------------- #
# Figure 8 -- Mode utilization pie
# -------------------------------------------------------------------- #
def plot_mode_utilization_pie(df: pd.DataFrame, path_stem: Path, config) -> list[Path]:
    counts = df["Mode"].value_counts()
    labels = [m for m in _MODE_ORDER if m in counts]
    sizes = [counts[m] for m in labels]
    fig, ax = _figure(config)
    ax.pie(sizes, labels=labels, autopct="%1.1f%%", colors=[_MODE_COLORS[m] for m in labels])
    ax.set_title("Authentication mode utilization over 24h")
    return save_figure(fig, path_stem, config)


# -------------------------------------------------------------------- #
# Figure 9 -- Attack detection hourly (stacked bar)
# -------------------------------------------------------------------- #
def plot_attack_detection_hourly(hourly: pd.DataFrame, path_stem: Path, config) -> list[Path]:
    fig, ax = _figure(config)
    bottom = np.zeros(len(hourly))
    for column, label in (("forgery_count", "Forgery"), ("replay_count", "Replay"), ("tampering_count", "Tampering")):
        ax.bar(hourly["hour"], hourly[column], bottom=bottom, label=label, color=_ATTACK_COLORS[label])
        bottom += hourly[column].to_numpy(dtype=float)
    ax.set_xlabel("Hour of day")
    ax.set_ylabel("Injected attack packets")
    ax.set_title("Injected attacks per hour by type")
    ax.legend()
    return save_figure(fig, path_stem, config)


# -------------------------------------------------------------------- #
# Figure 10/11 -- Latency / Energy through time
# -------------------------------------------------------------------- #
def plot_latency_vs_time(df: pd.DataFrame, path_stem: Path, config) -> list[Path]:
    ordered = df.sort_values("Timestamp")
    fig, ax = _figure(config)
    for mode in _MODE_ORDER:
        sub = ordered[ordered["Mode"] == mode]
        ax.scatter(_hours(sub), sub["Latency_ms"], s=6, alpha=0.5, color=_MODE_COLORS[mode], label=mode)
    ax.set_xlabel("Time (h)")
    ax.set_ylabel("Latency (ms)")
    ax.set_title("Authentication latency over 24h")
    ax.legend()
    return save_figure(fig, path_stem, config)


def plot_energy_vs_time(df: pd.DataFrame, path_stem: Path, config) -> list[Path]:
    ordered = df.sort_values("Timestamp")
    fig, ax = _figure(config)
    for mode in _MODE_ORDER:
        sub = ordered[ordered["Mode"] == mode]
        ax.scatter(_hours(sub), sub["Energy_uJ"], s=6, alpha=0.5, color=_MODE_COLORS[mode], label=mode)
    ax.set_xlabel("Time (h)")
    ax.set_ylabel("Energy (µJ)")
    ax.set_yscale("log")
    ax.set_title("Per-packet authentication energy over 24h")
    ax.legend()
    return save_figure(fig, path_stem, config)


# -------------------------------------------------------------------- #
# Figure 12 -- Battery vs authentication mode
# -------------------------------------------------------------------- #
def plot_battery_vs_mode(df: pd.DataFrame, path_stem: Path, config) -> list[Path]:
    fig, ax = _figure(config)
    for i, mode in enumerate(_MODE_ORDER):
        sub = df[df["Mode"] == mode]
        jitter = np.random.default_rng(0).normal(0, 0.05, size=len(sub))
        ax.scatter(
            np.full(len(sub), i) + jitter, sub["BatteryRemaining_pct"], s=10, alpha=0.4, color=_MODE_COLORS[mode]
        )
    ax.set_xticks(range(len(_MODE_ORDER)))
    ax.set_xticklabels(_MODE_ORDER)
    ax.set_xlabel("Authentication mode")
    ax.set_ylabel("Battery remaining (%)")
    ax.set_title("Battery level vs. selected authentication mode")
    return save_figure(fig, path_stem, config)


# -------------------------------------------------------------------- #
# Figure 16 -- Mode transition frequency
# -------------------------------------------------------------------- #
def compute_mode_transitions(df: pd.DataFrame) -> pd.Series:
    ordered = df.sort_values("Timestamp")["Mode"]
    transitions = (ordered.shift(1) + "→" + ordered)[ordered.shift(1) != ordered].dropna()
    return transitions.value_counts()


def plot_mode_transitions(df: pd.DataFrame, path_stem: Path, config) -> list[Path]:
    counts = compute_mode_transitions(df)
    fig, ax = _figure(config)
    ax.bar(counts.index.astype(str), counts.to_numpy(), color="#1f77b4")
    ax.set_xlabel("Transition")
    ax.set_ylabel("Count")
    ax.set_title("Authentication mode transition frequency")
    ax.tick_params(axis="x", rotation=45)
    return save_figure(fig, path_stem, config)


# -------------------------------------------------------------------- #
# Figure 17 -- Hourly battery percentage
# -------------------------------------------------------------------- #
def plot_battery_percentage(hourly: pd.DataFrame, path_stem: Path, config) -> list[Path]:
    fig, ax = _figure(config)
    ax.plot(hourly["hour"], hourly["battery_remaining_pct"], marker="o", color="#1f77b4")
    ax.set_xlabel("Hour of day")
    ax.set_ylabel("Battery remaining (%)")
    ax.set_ylim(0, 100)
    ax.set_title("Hourly battery percentage")
    return save_figure(fig, path_stem, config)


# -------------------------------------------------------------------- #
# Figure 18 -- Packet timeline
# -------------------------------------------------------------------- #
def plot_packet_timeline(df: pd.DataFrame, path_stem: Path, config) -> list[Path]:
    ordered = df.sort_values("Timestamp").reset_index(drop=True)
    fig, ax = _figure(config)
    for attack_type, color in _ATTACK_COLORS.items():
        sub = ordered[ordered["AttackType"] == attack_type]
        marker = "o" if attack_type == "Normal" else "x"
        ax.scatter(
            _hours(sub),
            np.where(sub["Success"] == 1, 1, 0),
            s=14,
            alpha=0.6,
            color=color,
            marker=marker,
            label=attack_type,
        )
    ax.set_yticks([0, 1])
    ax.set_yticklabels(["Rejected", "Accepted"])
    ax.set_xlabel("Time (h)")
    ax.set_title("Packet timeline: outcome by attack type")
    ax.legend()
    return save_figure(fig, path_stem, config)


# -------------------------------------------------------------------- #
# Figure 19 -- Confusion matrix (ground-truth AttackType, not string-inferred)
# -------------------------------------------------------------------- #
def plot_confusion_matrix(df: pd.DataFrame, path_stem: Path, config) -> list[Path]:
    matrix = compute_confusion_matrix(df)
    fig, ax = _figure(config)
    im = ax.imshow(matrix.values, cmap="viridis", aspect="auto")
    ax.set_xticks(range(matrix.shape[1]))
    ax.set_xticklabels(matrix.columns)
    ax.set_yticks(range(matrix.shape[0]))
    ax.set_yticklabels(matrix.index)
    for i in range(matrix.shape[0]):
        for j in range(matrix.shape[1]):
            ax.text(j, i, str(matrix.iat[i, j]), ha="center", va="center", color="white")
    ax.set_xlabel("Fog decision")
    ax.set_ylabel("Actual packet category")
    ax.set_title("Authentication confusion matrix")
    fig.colorbar(im, ax=ax, label="Count")
    return save_figure(fig, path_stem, config)


# -------------------------------------------------------------------- #
# Figure 20 -- System overview (composite)
# -------------------------------------------------------------------- #
def plot_system_overview_timeline(df: pd.DataFrame, hourly: pd.DataFrame, path_stem: Path, config) -> list[Path]:
    ordered = df.sort_values("Timestamp")
    fig, axes = plt_subplots_5(config)
    ax_batt, ax_harvest, ax_mode, ax_attack, ax_success = axes

    for node_id in sorted(ordered["Node"].unique()):
        sub = ordered[ordered["Node"] == node_id]
        ax_batt.plot(_hours(sub), sub["BatteryRemaining_pct"], label=f"Node {node_id}", linewidth=1.0)
    ax_batt.set_ylabel("Battery (%)")
    ax_batt.legend(fontsize=7, ncols=3)

    ax_harvest.plot(hourly["hour"], hourly["energy_harvested_uj"] / 1e6, color="#2ca02c")
    ax_harvest.set_ylabel("Harvest (J/h)")

    levels = ordered["Mode"].map(_MODE_LEVEL)
    ax_mode.step(_hours(ordered), levels, where="post", color="#1f77b4")
    ax_mode.set_yticks(list(_MODE_LEVEL.values()))
    ax_mode.set_yticklabels(list(_MODE_LEVEL.keys()))
    ax_mode.set_ylabel("Mode")

    for attack_type, color in _ATTACK_COLORS.items():
        if attack_type == "Normal":
            continue
        sub = ordered[ordered["AttackType"] == attack_type]
        ax_attack.scatter(_hours(sub), np.ones(len(sub)), s=10, color=color, label=attack_type, marker="x")
    ax_attack.set_yticks([])
    ax_attack.set_ylabel("Attacks")
    ax_attack.legend(fontsize=7, ncols=3, loc="upper right")

    ax_success.scatter(_hours(ordered), ordered["Success"], s=4, alpha=0.4, color="#1f77b4")
    ax_success.set_yticks([0, 1])
    ax_success.set_yticklabels(["Reject", "Accept"])
    ax_success.set_ylabel("Outcome")
    ax_success.set_xlabel("Time (h)")

    fig.suptitle("EH-CLAP 24h system overview: battery, harvest, mode, attacks, outcomes")
    return save_figure(fig, path_stem, config)


def plt_subplots_5(config):
    import matplotlib.pyplot as plt

    fig, axes = plt.subplots(5, 1, figsize=(config.figure_width_in, config.figure_height_in * 2.2), sharex=True)
    fig.subplots_adjust(hspace=0.35)
    return fig, axes
