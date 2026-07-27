"""Phase D11 -- every required publication-quality figure.

Each ``plot_*`` function takes its data, an output path *stem* (no
extension), and a :class:`~puf_simulation.config.schema.PlotsConfig`, and
returns the list of files written (one per configured format, each at
``config.dpi`` and >= 300 DPI). Figures never call ``plt.show()`` -- this
module is for batch, file-based rendering (CLI, notebooks, CI).
"""

from __future__ import annotations

import matplotlib

matplotlib.use("Agg")

from pathlib import Path  # noqa: E402

import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import seaborn as sns  # noqa: E402

from puf_simulation.config.schema import PlotsConfig  # noqa: E402
from puf_simulation.visualization import palette as pal  # noqa: E402

# seaborn supplies the statistical estimators (KDE, ECDF) used below and a
# neutral base theme; the workspace's validated, CVD-safe hex palette
# (puf_simulation.visualization.palette) always wins for actual color, since
# arbitrary seaborn/matplotlib palette names aren't guaranteed colorblind-safe.
sns.set_theme(context="notebook", style="white", font="sans-serif")


def _figure(config: PlotsConfig) -> tuple[plt.Figure, plt.Axes]:
    try:
        plt.style.use(config.style)
    except OSError:
        pass  # unknown style name -- fall back to the seaborn/matplotlib defaults set above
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


# --------------------------------------------------------------------------
# per-cell figures (enrollment / reliability output)
# --------------------------------------------------------------------------
def plot_bit_stability_histogram(confidence: np.ndarray, path_stem: Path, config: PlotsConfig) -> list[Path]:
    fig, ax = _figure(config)
    sns.histplot(x=confidence, bins=40, kde=True, color=pal.categorical(0), edgecolor=pal.CHART_SURFACE, ax=ax)
    if ax.lines:
        ax.lines[0].set_color(pal.INK_SECONDARY)
    ax.set_xlabel("Per-cell confidence (fraction agreeing with majority)")
    ax.set_ylabel("Cell count")
    ax.set_title("Bit stability distribution")
    return save_figure(fig, path_stem, config)


def plot_reliability_histogram(reliability_score: np.ndarray, path_stem: Path, config: PlotsConfig) -> list[Path]:
    fig, ax = _figure(config)
    sns.histplot(x=reliability_score, bins=40, kde=True, color=pal.categorical(4), edgecolor=pal.CHART_SURFACE, ax=ax)
    if ax.lines:
        ax.lines[0].set_color(pal.INK_SECONDARY)
    ax.set_xlabel("Reliability score")
    ax.set_ylabel("Cell count")
    ax.set_title("Reliability score distribution")
    return save_figure(fig, path_stem, config)


def plot_reliability_cumulative(reliability_score: np.ndarray, path_stem: Path, config: PlotsConfig) -> list[Path]:
    fig, ax = _figure(config)
    sns.ecdfplot(x=reliability_score, color=pal.categorical(0), linewidth=2, ax=ax)
    ax.set_xlabel("Reliability score")
    ax.set_ylabel("Cumulative fraction of cells")
    ax.set_title("Reliability score -- cumulative distribution")
    return save_figure(fig, path_stem, config)


def plot_spatial_reliability_heatmap(
    reliability_score: np.ndarray, memory_size_bytes: int, path_stem: Path, config: PlotsConfig
) -> list[Path]:
    """Reshapes the per-cell reliability score into a 2D grid (8 bits/row's
    worth of cells wide, chosen automatically) and renders it as a heatmap so
    spatial clustering of weak cells is visible.
    """
    n = reliability_score.size
    width = int(np.ceil(np.sqrt(n)))
    height = int(np.ceil(n / width))
    padded = np.full(width * height, np.nan)
    padded[:n] = reliability_score
    grid = padded.reshape(height, width)

    fig, ax = _figure(config)
    im = ax.imshow(grid, cmap=pal.sequential_blue_cmap(), vmin=0.0, vmax=1.0, aspect="auto")
    cbar = fig.colorbar(im, ax=ax)
    cbar.set_label("Reliability score", color=pal.INK_SECONDARY)
    cbar.ax.tick_params(colors=pal.INK_SECONDARY)
    ax.set_title(f"Spatial reliability map ({memory_size_bytes}B)")
    ax.set_xlabel("Cell column")
    ax.set_ylabel("Cell row")
    return save_figure(fig, path_stem, config)


# --------------------------------------------------------------------------
# Monte Carlo / noise-sweep figures
# --------------------------------------------------------------------------
def _errorbar_by_group(ax: plt.Axes, df: pd.DataFrame, value_col: str, color: str, label: str | None = None) -> None:
    from puf_simulation.statistics.engine import StatisticsEngine

    summary = StatisticsEngine.summarize_by_group(df, "noise_level", value_col)
    ax.errorbar(
        summary["noise_level"],
        summary["mean"],
        yerr=[summary["mean"] - summary["ci_low"], summary["ci_high"] - summary["mean"]],
        marker="o",
        markersize=6,
        color=color,
        ecolor=color,
        elinewidth=1.5,
        capsize=4,
        linewidth=2,
        label=label,
    )


def plot_ber_vs_noise(df: pd.DataFrame, path_stem: Path, config: PlotsConfig) -> list[Path]:
    fig, ax = _figure(config)
    _errorbar_by_group(ax, df, "ber", pal.categorical(0))
    ax.set_xlabel("Injected random-flip noise level")
    ax.set_ylabel("Bit error rate (mean +/- 95% CI)")
    ax.set_title("BER vs. noise level")
    return save_figure(fig, path_stem, config)


def plot_fer_vs_noise(df: pd.DataFrame, path_stem: Path, config: PlotsConfig) -> list[Path]:
    fer_df = df.assign(fer=(~df["reconstruction_success"]).astype(float))
    fig, ax = _figure(config)
    _errorbar_by_group(ax, fer_df, "fer", pal.categorical(5))
    ax.set_xlabel("Injected random-flip noise level")
    ax.set_ylabel("Frame (reconstruction) error rate (mean +/- 95% CI)")
    ax.set_title("FER vs. noise level")
    ax.set_ylim(-0.05, 1.05)
    return save_figure(fig, path_stem, config)


def plot_reliable_bit_distribution(df: pd.DataFrame, path_stem: Path, config: PlotsConfig) -> list[Path]:
    fig, ax = _figure(config)
    ax.hist(df["reliable_bit_count"], bins=30, color=pal.categorical(2), edgecolor=pal.CHART_SURFACE, linewidth=0.5)
    ax.set_xlabel("Reliable bit count per enrolled device")
    ax.set_ylabel("Device count")
    ax.set_title("Reliable-bit-count distribution across trials")
    return save_figure(fig, path_stem, config)


def plot_key_reproducibility(df: pd.DataFrame, path_stem: Path, config: PlotsConfig) -> list[Path]:
    key_df = df.assign(key_reproducible=df["key_reproducible"].astype(float))
    fig, ax = _figure(config)
    _errorbar_by_group(ax, key_df, "key_reproducible", pal.categorical(6))
    ax.set_xlabel("Injected random-flip noise level")
    ax.set_ylabel("Key reproducibility rate (mean +/- 95% CI)")
    ax.set_title("Device-key reproducibility vs. noise level")
    ax.set_ylim(-0.05, 1.05)
    return save_figure(fig, path_stem, config)


def plot_confidence_intervals(
    summary_df: pd.DataFrame, group_col: str, path_stem: Path, config: PlotsConfig
) -> list[Path]:
    """Generic errorbar plot from a :meth:`StatisticsEngine.summarize_by_group` table."""
    fig, ax = _figure(config)
    ax.errorbar(
        summary_df[group_col],
        summary_df["mean"],
        yerr=[summary_df["mean"] - summary_df["ci_low"], summary_df["ci_high"] - summary_df["mean"]],
        marker="o",
        markersize=6,
        color=pal.categorical(0),
        ecolor=pal.categorical(0),
        capsize=4,
        linewidth=2,
    )
    ax.set_xlabel(group_col)
    ax.set_ylabel("Mean (95% CI)")
    ax.set_title(f"Confidence intervals by {group_col}")
    return save_figure(fig, path_stem, config)


def plot_monte_carlo_convergence(success_series: pd.Series, path_stem: Path, config: PlotsConfig) -> list[Path]:
    """Running mean of a boolean success column across trials -- shows how
    many trials were needed for the estimate to stabilize.
    """
    values = success_series.astype(float).to_numpy()
    running_mean = np.cumsum(values) / np.arange(1, values.size + 1)

    fig, ax = _figure(config)
    ax.plot(np.arange(1, values.size + 1), running_mean, color=pal.categorical(1), linewidth=2)
    ax.axhline(running_mean[-1], color=pal.INK_MUTED, linestyle="--", linewidth=1)
    ax.set_xlabel("Trial number")
    ax.set_ylabel("Running mean success rate")
    ax.set_title("Monte Carlo convergence")
    return save_figure(fig, path_stem, config)


def save_all_enrollment_plots(
    reliability_score: np.ndarray, confidence: np.ndarray, memory_size_bytes: int, out_dir: Path, config: PlotsConfig
) -> list[Path]:
    """Convenience: every enrollment/reliability figure into ``out_dir``."""
    out_dir = Path(out_dir)
    written: list[Path] = []
    written += plot_bit_stability_histogram(confidence, out_dir / "bit_stability_histogram", config)
    written += plot_reliability_histogram(reliability_score, out_dir / "reliability_histogram", config)
    written += plot_reliability_cumulative(reliability_score, out_dir / "reliability_cumulative", config)
    written += plot_spatial_reliability_heatmap(
        reliability_score, memory_size_bytes, out_dir / "spatial_reliability_heatmap", config
    )
    return written


def save_all_monte_carlo_plots(df: pd.DataFrame, out_dir: Path, config: PlotsConfig) -> list[Path]:
    """Convenience: every Monte Carlo sweep figure into ``out_dir``."""
    out_dir = Path(out_dir)
    written: list[Path] = []
    written += plot_ber_vs_noise(df, out_dir / "ber_vs_noise", config)
    written += plot_fer_vs_noise(df, out_dir / "fer_vs_noise", config)
    written += plot_reliable_bit_distribution(df, out_dir / "reliable_bit_distribution", config)
    written += plot_key_reproducibility(df, out_dir / "key_reproducibility", config)
    zero_noise = df[df["noise_level"] == df["noise_level"].min()]
    if not zero_noise.empty:
        written += plot_monte_carlo_convergence(
            zero_noise["reconstruction_success"], out_dir / "monte_carlo_convergence", config
        )
    return written
