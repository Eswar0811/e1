"""Matplotlib plotting helpers, built on top of :class:`StatisticsEngine`.

Every function returns the ``Figure`` it built (never calls ``plt.show()``)
so callers — scripts, tests, or the Streamlit dashboard via ``st.pyplot`` —
control how/whether it's displayed or saved.
"""

from __future__ import annotations

from pathlib import Path

import matplotlib

# Every function here only ever returns a Figure (see module docstring) --
# it never needs a GUI. Forcing the non-interactive Agg backend keeps
# `fog plots` (and anything else that imports this module outside of
# Streamlit, which sets its own backend) from trying to open a real window,
# which can hang indefinitely in headless/CI/sandboxed environments.
matplotlib.use("Agg")

import matplotlib.figure
import matplotlib.pyplot as plt

from fog.analytics.statistics import StatisticsEngine

_SUCCESS = "AUTH_SUCCESS"


def _new_fig(figsize: tuple[float, float] = (8, 4.5)) -> tuple[matplotlib.figure.Figure, plt.Axes]:
    fig, ax = plt.subplots(figsize=figsize)
    return fig, ax


def plot_auth_result_breakdown(stats: StatisticsEngine, limit: int | None = None) -> matplotlib.figure.Figure:
    df = stats.dataframe(limit)
    fig, ax = _new_fig((5, 5))
    if df.empty:
        ax.set_title("No data yet")
        return fig
    counts = df["auth_result"].value_counts()
    ax.pie(counts.values, labels=counts.index, autopct="%1.1f%%", startangle=90)
    ax.set_title("Authentication Result Breakdown")
    return fig


def plot_packet_rate(stats: StatisticsEngine, limit: int | None = None, freq: str = "1s") -> matplotlib.figure.Figure:
    series = stats.packet_rate(limit, freq)
    fig, ax = _new_fig()
    if series.empty:
        ax.set_title("No data yet")
        return fig
    if series.index.max() == series.index.min():
        # A zero-width time range (e.g. every packet landed in the same
        # bucket, common with a small/fresh database) sends matplotlib's
        # datetime tick locator down a pathologically slow path. A plain
        # bar sidesteps that axis machinery entirely for this rare case.
        ax.bar([str(series.index[0])], series.to_numpy())
    else:
        series.plot(ax=ax)
    ax.set_title("Packet Rate")
    ax.set_xlabel("Time")
    ax.set_ylabel(f"Packets / {freq}")
    return fig


def plot_rssi_snr_scatter(stats: StatisticsEngine, limit: int | None = None) -> matplotlib.figure.Figure:
    df = stats.dataframe(limit)
    fig, ax = _new_fig()
    if df.empty:
        ax.set_title("No data yet")
        return fig
    for node_id, group in df.groupby("node_id"):
        ax.scatter(group["rssi"], group["snr"], label=f"node {node_id}", alpha=0.6)
    ax.set_xlabel("RSSI (dBm)")
    ax.set_ylabel("SNR (dB)")
    ax.set_title("RSSI vs SNR by Node")
    ax.legend()
    return fig


def plot_node_activity(stats: StatisticsEngine, limit: int | None = None) -> matplotlib.figure.Figure:
    per_node = stats.per_node(limit)
    fig, ax = _new_fig()
    if per_node.empty:
        ax.set_title("No data yet")
        return fig
    ax.bar(per_node["node_id"].astype(str), per_node["packets"])
    ax.set_xlabel("Node ID")
    ax.set_ylabel("Packet Count")
    ax.set_title("Node Activity")
    return fig


def plot_latency_distribution(stats: StatisticsEngine, limit: int | None = None) -> matplotlib.figure.Figure:
    df = stats.dataframe(limit)
    fig, ax = _new_fig()
    if df.empty:
        ax.set_title("No data yet")
        return fig
    ax.hist(df["latency_ms"].dropna(), bins=30)
    ax.set_xlabel("Processing Latency (ms)")
    ax.set_ylabel("Count")
    ax.set_title("Latency Distribution")
    return fig


def plot_energy_timeline(stats: StatisticsEngine, limit: int | None = None) -> matplotlib.figure.Figure:
    df = stats.dataframe(limit)
    fig, ax = _new_fig()
    if df.empty or df["energy"].isna().all():
        ax.set_title("No energy data yet")
        return fig
    for node_id, group in df.groupby("node_id"):
        ax.plot(group["created_at_dt"], group["energy"], label=f"node {node_id}", marker=".", linestyle="-")
    ax.set_xlabel("Time")
    ax.set_ylabel("Energy (%)")
    ax.set_title("Energy Timeline")
    ax.legend()
    fig.autofmt_xdate()
    return fig


def save_all(stats: StatisticsEngine, out_dir: Path, limit: int | None = None) -> list[Path]:
    """Render every plot to PNG files under ``out_dir``; returns the paths written."""
    out_dir.mkdir(parents=True, exist_ok=True)
    plotters = {
        "auth_result_breakdown": plot_auth_result_breakdown,
        "packet_rate": plot_packet_rate,
        "rssi_snr_scatter": plot_rssi_snr_scatter,
        "node_activity": plot_node_activity,
        "latency_distribution": plot_latency_distribution,
        "energy_timeline": plot_energy_timeline,
    }
    paths = []
    for name, plotter in plotters.items():
        fig = plotter(stats, limit)
        path = out_dir / f"{name}.png"
        fig.savefig(path, dpi=150, bbox_inches="tight")
        plt.close(fig)
        paths.append(path)
    return paths
