"""Phase E10 -- every required publication-quality figure.

Each ``plot_*`` function takes its data, an output path *stem* (no extension),
and a :class:`~energy_simulation.config.schema.PlotsConfig`, and returns the
list of files written (one per configured format, each at ``config.dpi`` and
>= 300 DPI). Figures never call ``plt.show()`` -- this module is for batch,
file-based rendering (CLI, notebooks, CI).

All figures are driven by the tidy trace DataFrame produced by
:mod:`energy_simulation.analytics.metrics`, so they render identically for
synthetic and measured data.
"""

from __future__ import annotations

import matplotlib

matplotlib.use("Agg")

from pathlib import Path  # noqa: E402

import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from energy_simulation.config.schema import AuthLevel, PlotsConfig  # noqa: E402
from energy_simulation.core.models import NodeState  # noqa: E402
from energy_simulation.visualization import palette as pal  # noqa: E402

_HOUR = 3600.0

# Fixed tier -> color ordering (strongest -> weakest) for the auth timeline.
_AUTH_ORDER: tuple[AuthLevel, ...] = (
    AuthLevel.MINIMAL,
    AuthLevel.LOW,
    AuthLevel.NORMAL,
    AuthLevel.HIGH,
    AuthLevel.CRITICAL,
)
_AUTH_RANK: dict[str, int] = {level.value: i for i, level in enumerate(_AUTH_ORDER)}


def _figure(config: PlotsConfig) -> tuple[plt.Figure, plt.Axes]:
    try:
        plt.style.use(config.style)
    except OSError:
        pass  # unknown style name -- fall back to defaults
    fig, ax = plt.subplots(figsize=(config.figure_width_in, config.figure_height_in))
    fig.patch.set_facecolor(pal.CHART_SURFACE)
    pal.apply_chrome(ax)
    return fig, ax


def save_figure(fig: plt.Figure, path_stem: Path, config: PlotsConfig) -> list[Path]:
    path_stem = Path(path_stem)
    path_stem.parent.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    for fmt in config.formats:
        out = path_stem.with_suffix(f".{fmt}")
        fig.savefig(out, dpi=config.dpi, format=fmt, facecolor=pal.CHART_SURFACE, bbox_inches="tight")
        written.append(out)
    plt.close(fig)
    return written


def _node_df(df: pd.DataFrame, node_id: int) -> pd.DataFrame:
    return df[df["node_id"] == node_id].sort_values("t_s")


# --------------------------------------------------------------------------
# single-node time-series figures
# --------------------------------------------------------------------------
def plot_energy_vs_time(df: pd.DataFrame, node_id: int, path_stem: Path, config: PlotsConfig) -> list[Path]:
    sub = _node_df(df, node_id)
    fig, ax = _figure(config)
    ax.plot(sub["t_s"] / _HOUR, sub["stored_energy_j"], color=pal.categorical(0), linewidth=1.8)
    ax.set_xlabel("Time (h)")
    ax.set_ylabel("Stored energy (J)")
    ax.set_title(f"Stored energy vs. time (node {node_id})")
    return save_figure(fig, path_stem, config)


def plot_harvested_power_vs_time(df: pd.DataFrame, node_id: int, path_stem: Path, config: PlotsConfig) -> list[Path]:
    sub = _node_df(df, node_id)
    fig, ax = _figure(config)
    ax.plot(sub["t_s"] / _HOUR, sub["harvested_power_w"] * 1000.0, color=pal.categorical(3), linewidth=1.8)
    ax.set_xlabel("Time (h)")
    ax.set_ylabel("Harvested power (mW)")
    ax.set_title(f"Harvested power vs. time (node {node_id})")
    return save_figure(fig, path_stem, config)


def plot_voltage_vs_time(df: pd.DataFrame, node_id: int, path_stem: Path, config: PlotsConfig) -> list[Path]:
    """Battery / supercapacitor terminal voltage over time."""
    sub = _node_df(df, node_id)
    fig, ax = _figure(config)
    ax.plot(sub["t_s"] / _HOUR, sub["voltage_v"], color=pal.categorical(4), linewidth=1.8)
    ax.set_xlabel("Time (h)")
    ax.set_ylabel("Terminal voltage (V)")
    ax.set_title(f"Storage voltage vs. time (node {node_id})")
    return save_figure(fig, path_stem, config)


def plot_soc_vs_time(df: pd.DataFrame, node_id: int, path_stem: Path, config: PlotsConfig) -> list[Path]:
    sub = _node_df(df, node_id)
    fig, ax = _figure(config)
    ax.plot(sub["t_s"] / _HOUR, sub["soc"], color=pal.categorical(1), linewidth=1.8)
    ax.axhline(0.5, color=pal.INK_MUTED, linestyle="--", linewidth=1, label="target reserve")
    ax.set_ylim(-0.02, 1.02)
    ax.set_xlabel("Time (h)")
    ax.set_ylabel("State of charge")
    ax.set_title(f"State of charge vs. time (node {node_id})")
    ax.legend(frameon=False)
    return save_figure(fig, path_stem, config)


def plot_auth_level_timeline(df: pd.DataFrame, node_id: int, path_stem: Path, config: PlotsConfig) -> list[Path]:
    """Authentication tier chosen at each transmit event, as an ordinal timeline."""
    sub = _node_df(df, node_id)
    tx = sub[sub["auth_level"].notna()]
    fig, ax = _figure(config)
    if not tx.empty:
        ranks = tx["auth_level"].map(_AUTH_RANK)
        ax.scatter(tx["t_s"] / _HOUR, ranks, c=[pal.categorical(int(r)) for r in ranks], s=14, zorder=3)
    ax.set_yticks(range(len(_AUTH_ORDER)))
    ax.set_yticklabels([lvl.value for lvl in _AUTH_ORDER])
    ax.set_xlabel("Time (h)")
    ax.set_ylabel("Authentication tier")
    ax.set_title(f"Adaptive authentication timeline (node {node_id})")
    return save_figure(fig, path_stem, config)


def plot_packet_transmissions(df: pd.DataFrame, node_id: int, path_stem: Path, config: PlotsConfig) -> list[Path]:
    """Cumulative delivered packets and instantaneous queue depth over time."""
    sub = _node_df(df, node_id)
    fig, ax = _figure(config)
    cumulative = sub["transmitted"].astype(int).cumsum()
    ax.plot(sub["t_s"] / _HOUR, cumulative, color=pal.categorical(2), linewidth=1.8, label="cumulative transmits")
    ax2 = ax.twinx()
    ax2.plot(
        sub["t_s"] / _HOUR,
        sub["packets_queued"],
        color=pal.categorical(5),
        linewidth=1.0,
        alpha=0.7,
        label="queue depth",
    )
    ax2.set_ylabel("Queue depth", color=pal.categorical(5))
    ax.set_xlabel("Time (h)")
    ax.set_ylabel("Cumulative transmits")
    ax.set_title(f"Packet transmissions (node {node_id})")
    return save_figure(fig, path_stem, config)


def plot_sleep_periods(df: pd.DataFrame, node_id: int, path_stem: Path, config: PlotsConfig) -> list[Path]:
    """Fraction of time spent in each node state (duty-cycle breakdown)."""
    sub = _node_df(df, node_id)
    counts = sub["state"].value_counts(normalize=True)
    states = [s.value for s in NodeState if s.value in counts.index]
    fig, ax = _figure(config)
    ax.bar(states, [counts[s] for s in states], color=[pal.categorical(i) for i in range(len(states))])
    ax.set_xlabel("Node state")
    ax.set_ylabel("Fraction of time")
    ax.set_title(f"State-occupancy / sleep periods (node {node_id})")
    plt.setp(ax.get_xticklabels(), rotation=30, ha="right")
    return save_figure(fig, path_stem, config)


def plot_lyapunov_queue(df: pd.DataFrame, node_id: int, path_stem: Path, config: PlotsConfig) -> list[Path]:
    sub = _node_df(df, node_id)
    fig, ax = _figure(config)
    ax.plot(sub["t_s"] / _HOUR, sub["lyapunov_queue"], color=pal.categorical(6), linewidth=1.5)
    ax.set_xlabel("Time (h)")
    ax.set_ylabel("Virtual energy-deficit queue Q(t)")
    ax.set_title(f"Lyapunov queue backlog (node {node_id})")
    return save_figure(fig, path_stem, config)


# --------------------------------------------------------------------------
# distribution / comparison figures
# --------------------------------------------------------------------------
def plot_energy_utilization_histogram(node_metrics: pd.DataFrame, path_stem: Path, config: PlotsConfig) -> list[Path]:
    fig, ax = _figure(config)
    values = node_metrics["energy_utilization"].dropna()
    ax.hist(values, bins=min(20, max(5, len(values))), color=pal.categorical(0), edgecolor=pal.CHART_SURFACE)
    ax.set_xlabel("Energy-utilization efficiency (consumed / harvested)")
    ax.set_ylabel("Node count")
    ax.set_title("Energy-utilization distribution across nodes")
    return save_figure(fig, path_stem, config)


def plot_node_lifetime_comparison(node_metrics: pd.DataFrame, path_stem: Path, config: PlotsConfig) -> list[Path]:
    fig, ax = _figure(config)
    ids = node_metrics["node_id"].astype(str)
    ax.bar(ids, node_metrics["lifetime_s"] / _HOUR, color=pal.categorical(1))
    ax.set_xlabel("Node")
    ax.set_ylabel("Alive time (h)")
    ax.set_title("Node lifetime comparison")
    if len(ids) > 20:
        ax.set_xticks([])
    return save_figure(fig, path_stem, config)


def plot_multinode_soc(df: pd.DataFrame, path_stem: Path, config: PlotsConfig, max_nodes: int = 10) -> list[Path]:
    """Overlaid SoC-vs-time for up to ``max_nodes`` nodes."""
    fig, ax = _figure(config)
    node_ids = sorted(df["node_id"].unique())[:max_nodes]
    for i, node_id in enumerate(node_ids):
        sub = _node_df(df, node_id)
        ax.plot(
            sub["t_s"] / _HOUR, sub["soc"], color=pal.categorical(i), linewidth=1.2, alpha=0.85, label=f"node {node_id}"
        )
    ax.set_ylim(-0.02, 1.02)
    ax.set_xlabel("Time (h)")
    ax.set_ylabel("State of charge")
    ax.set_title("Multi-node state-of-charge comparison")
    if len(node_ids) <= 10:
        ax.legend(frameon=False, ncol=2, fontsize=8)
    return save_figure(fig, path_stem, config)


def plot_auth_success_vs_energy(df: pd.DataFrame, path_stem: Path, config: PlotsConfig) -> list[Path]:
    """Authentication success rate binned by state-of-charge -- the core E4
    reliability-versus-available-energy figure."""
    tx = df[df["auth_level"].notna()].copy()
    fig, ax = _figure(config)
    if not tx.empty:
        bins = np.linspace(0, 1, 11)
        tx["soc_bin"] = pd.cut(tx["soc"], bins=bins, include_lowest=True)
        grouped = tx.groupby("soc_bin", observed=True)["auth_success"].mean()
        centers = [interval.mid for interval in grouped.index]
        ax.plot(centers, grouped.to_numpy(), marker="o", color=pal.categorical(0), linewidth=2)
    ax.set_ylim(-0.02, 1.02)
    ax.set_xlabel("State of charge")
    ax.set_ylabel("Authentication success rate")
    ax.set_title("Authentication reliability vs. available energy")
    return save_figure(fig, path_stem, config)


def save_all_node_plots(df: pd.DataFrame, node_id: int, out_dir: Path, config: PlotsConfig) -> list[Path]:
    """Every single-node figure into ``out_dir``."""
    out_dir = Path(out_dir)
    written: list[Path] = []
    written += plot_energy_vs_time(df, node_id, out_dir / f"node{node_id}_energy_vs_time", config)
    written += plot_harvested_power_vs_time(df, node_id, out_dir / f"node{node_id}_harvested_power", config)
    written += plot_voltage_vs_time(df, node_id, out_dir / f"node{node_id}_voltage", config)
    written += plot_soc_vs_time(df, node_id, out_dir / f"node{node_id}_soc", config)
    written += plot_auth_level_timeline(df, node_id, out_dir / f"node{node_id}_auth_timeline", config)
    written += plot_packet_transmissions(df, node_id, out_dir / f"node{node_id}_transmissions", config)
    written += plot_sleep_periods(df, node_id, out_dir / f"node{node_id}_sleep_periods", config)
    written += plot_lyapunov_queue(df, node_id, out_dir / f"node{node_id}_lyapunov_queue", config)
    return written


def save_all_fleet_plots(
    df: pd.DataFrame, node_metrics: pd.DataFrame, out_dir: Path, config: PlotsConfig
) -> list[Path]:
    """Every distribution / comparison figure into ``out_dir``."""
    out_dir = Path(out_dir)
    written: list[Path] = []
    written += plot_energy_utilization_histogram(node_metrics, out_dir / "energy_utilization_histogram", config)
    written += plot_node_lifetime_comparison(node_metrics, out_dir / "node_lifetime_comparison", config)
    written += plot_multinode_soc(df, out_dir / "multinode_soc", config)
    written += plot_auth_success_vs_energy(df, out_dir / "auth_success_vs_energy", config)
    return written
