"""Experiment 1 -- required figure suite (matplotlib only, no seaborn).

Each ``plot_*`` function takes its data, an output path *stem* (no
extension), and a :class:`~experiment1.config.PlotsConfig`, and returns
the list of files written (one per configured format). Figures never call
``plt.show()`` -- this module is for batch, file-based rendering (CLI, CI).
"""

from __future__ import annotations

import matplotlib

matplotlib.use("Agg")

from pathlib import Path  # noqa: E402

import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from experiment1.config import Experiment1Config, PlotsConfig, resolve_path  # noqa: E402

#: A small fixed categorical palette, cycled by board index so figures are
#: colorblind-legible without depending on seaborn.
_PALETTE = ("#1f77b4", "#ff7f0e", "#2ca02c", "#d62728", "#9467bd", "#8c564b")


def _color(index: int) -> str:
    return _PALETTE[index % len(_PALETTE)]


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


def plot_ber_histogram(ber_df: pd.DataFrame, path_stem: Path, config: PlotsConfig) -> list[Path]:
    """Overlaid per-board intra-device BER distributions."""
    fig, ax = _figure(config)
    boards = list(ber_df["board"].unique())
    for i, board in enumerate(boards):
        values = ber_df.loc[ber_df["board"] == board, "ber"]
        ax.hist(values, bins=20, alpha=0.6, label=board, color=_color(i), edgecolor="white")
    ax.set_xlabel("Intra-device bit error rate")
    ax.set_ylabel("Capture count")
    ax.set_title("BER distribution per board")
    ax.legend()
    return save_figure(fig, path_stem, config)


def plot_hd_histogram(hd_matrix: pd.DataFrame, path_stem: Path, config: PlotsConfig) -> list[Path]:
    """Histogram of every pairwise inter-device Hamming distance (upper triangle only)."""
    values = hd_matrix.to_numpy()
    n = values.shape[0]
    pairwise = [values[i, j] for i in range(n) for j in range(i + 1, n)]

    fig, ax = _figure(config)
    if pairwise:
        ax.hist(pairwise, bins=min(20, max(3, len(pairwise))), color=_color(3), edgecolor="white")
    ax.axvline(0.5, color="black", linestyle="--", linewidth=1, label="ideal (0.5)")
    ax.set_xlabel("Normalized inter-device Hamming distance")
    ax.set_ylabel("Board-pair count")
    ax.set_title("Inter-device Hamming distance distribution")
    ax.legend()
    return save_figure(fig, path_stem, config)


def plot_boxplot(ber_df: pd.DataFrame, path_stem: Path, config: PlotsConfig) -> list[Path]:
    """Per-board BER boxplot."""
    fig, ax = _figure(config)
    boards = list(ber_df["board"].unique())
    data = [ber_df.loc[ber_df["board"] == board, "ber"].to_numpy() for board in boards]
    if data:
        ax.boxplot(data, tick_labels=boards, showmeans=True)
    ax.set_xlabel("Board")
    ax.set_ylabel("Intra-device bit error rate")
    ax.set_title("BER distribution per board")
    return save_figure(fig, path_stem, config)


def plot_heatmap(hd_matrix: pd.DataFrame, path_stem: Path, config: PlotsConfig) -> list[Path]:
    """Pairwise inter-device Hamming distance matrix, annotated."""
    fig, ax = _figure(config)
    values = hd_matrix.to_numpy()
    im = ax.imshow(values, cmap="viridis", vmin=0.0, vmax=1.0, aspect="auto")
    ax.set_xticks(range(len(hd_matrix.columns)))
    ax.set_xticklabels(hd_matrix.columns, rotation=45, ha="right")
    ax.set_yticks(range(len(hd_matrix.index)))
    ax.set_yticklabels(hd_matrix.index)
    for i in range(values.shape[0]):
        for j in range(values.shape[1]):
            ax.text(j, i, f"{values[i, j]:.3f}", ha="center", va="center", color="white", fontsize=8)
    cbar = fig.colorbar(im, ax=ax)
    cbar.set_label("Normalized Hamming distance")
    ax.set_title("Inter-device Hamming distance heatmap")
    return save_figure(fig, path_stem, config)


def plot_reference_bits(references: dict[str, np.ndarray], path_stem: Path, config: PlotsConfig) -> list[Path]:
    """Each board's reference bit pattern, reshaped into a 2D grid, one subplot per board."""
    boards = list(references)
    fig, axes = plt.subplots(1, len(boards), figsize=(config.figure_width_in, config.figure_height_in))
    if len(boards) == 1:
        axes = [axes]
    for ax, board in zip(axes, boards):
        bits = references[board]
        width = int(np.ceil(np.sqrt(bits.size)))
        height = int(np.ceil(bits.size / width))
        padded = np.full(width * height, np.nan)
        padded[: bits.size] = bits
        grid = padded.reshape(height, width)
        ax.imshow(grid, cmap="gray_r", vmin=0.0, vmax=1.0, aspect="auto")
        ax.set_title(board)
        ax.set_xticks([])
        ax.set_yticks([])
    fig.suptitle("Reference bit patterns")
    return save_figure(fig, path_stem, config)


def save_all_plots(config: Experiment1Config, boards: list[str] | None = None) -> list[Path]:
    """Load every board's analysis output and render the full figure suite."""
    from experiment1.enrollment import EnrollmentEngine
    from experiment1.models import EnrollmentMetadata

    targets = boards if boards is not None else config.boards
    results_dir = resolve_path(Path(config.output.output_dir))
    plots_dir = resolve_path(Path(config.output.plots_dir))

    ber_path = results_dir / "ber_per_capture.csv"
    ber_df = pd.read_csv(ber_path) if ber_path.exists() else pd.DataFrame(columns=["board", "capture_index", "ber"])

    hd_path = results_dir / "hd_matrix.csv"
    hd_matrix = pd.read_csv(hd_path, index_col=0) if hd_path.exists() else pd.DataFrame()

    references: dict[str, np.ndarray] = {}
    for board in targets:
        ref_csv = results_dir / board / "reference.csv"
        if not ref_csv.exists():
            continue
        placeholder_meta = EnrollmentMetadata(board=board, capture_count=0, bit_length=0, majority_threshold=0.5)
        enrollment = EnrollmentEngine.load_reference(ref_csv, placeholder_meta)
        references[board] = enrollment.reference_bits

    written: list[Path] = []
    if not ber_df.empty:
        written += plot_ber_histogram(ber_df, plots_dir / "ber_histogram", config.plots)
        written += plot_boxplot(ber_df, plots_dir / "boxplot", config.plots)
    if not hd_matrix.empty:
        written += plot_hd_histogram(hd_matrix, plots_dir / "hd_histogram", config.plots)
        written += plot_heatmap(hd_matrix, plots_dir / "heatmap", config.plots)
    if references:
        written += plot_reference_bits(references, plots_dir / "reference_bits", config.plots)
    return written
