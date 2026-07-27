"""Publication-quality figures (Phase F9).

Every ``plot_*`` function takes its data, an output path *stem* (no
extension), and a :class:`~rf_pipeline.config.schema.PlotsConfig`, and
returns the list of files written (one per configured format, each at
``config.dpi`` and >= 300 DPI). Figures never call ``plt.show()`` — this
module is for batch, file-based rendering (CLI, notebooks, CI). Mirrors
``puf_simulation/visualization/plots.py``.
"""

from __future__ import annotations

import matplotlib

matplotlib.use("Agg")

from pathlib import Path  # noqa: E402

import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
from sklearn.metrics import auc, precision_recall_curve, roc_curve  # noqa: E402

from rf_pipeline.config.schema import PlotsConfig  # noqa: E402
from rf_pipeline.training.trainer import TrainingHistory  # noqa: E402
from rf_pipeline.visualization import palette as pal  # noqa: E402

plt.rcParams["font.family"] = "sans-serif"


def _figure(config: PlotsConfig) -> tuple[plt.Figure, plt.Axes]:
    try:
        plt.style.use(config.style)
    except OSError:
        pass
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
# signal-domain figures
# --------------------------------------------------------------------------
def plot_iq_waveform(samples: np.ndarray, sample_rate_hz: float, path_stem: Path, config: PlotsConfig) -> list[Path]:
    fig, ax = _figure(config)
    t = np.arange(samples.shape[0]) / sample_rate_hz * 1e6
    ax.plot(t, samples.real, color=pal.categorical(0), linewidth=0.8, label="I")
    ax.plot(t, samples.imag, color=pal.categorical(1), linewidth=0.8, label="Q")
    ax.set_xlabel("Time (µs)")
    ax.set_ylabel("Amplitude")
    ax.set_title("IQ Waveform")
    ax.legend(frameon=False)
    return save_figure(fig, path_stem, config)


def _plot_spectrogram_image(
    spectrogram: np.ndarray, path_stem: Path, config: PlotsConfig, title: str, colorbar_label: str
) -> list[Path]:
    fig, ax = _figure(config)
    im = ax.imshow(spectrogram, aspect="auto", origin="lower", cmap=pal.sequential_blue_cmap())
    fig.colorbar(im, ax=ax, label=colorbar_label)
    ax.set_xlabel("Time frame")
    ax.set_ylabel("Frequency bin")
    ax.set_title(title)
    return save_figure(fig, path_stem, config)


def plot_spectrogram(spectrogram: np.ndarray, path_stem: Path, config: PlotsConfig) -> list[Path]:
    return _plot_spectrogram_image(spectrogram, path_stem, config, "Spectrogram (magnitude)", "Magnitude")


def plot_log_spectrogram(spectrogram: np.ndarray, path_stem: Path, config: PlotsConfig) -> list[Path]:
    return _plot_spectrogram_image(spectrogram, path_stem, config, "Spectrogram (log-magnitude)", "Magnitude (dB)")


# --------------------------------------------------------------------------
# evaluation figures
# --------------------------------------------------------------------------
def plot_confusion_matrix(
    confusion_matrix: list[list[int]], labels: list[str], path_stem: Path, config: PlotsConfig
) -> list[Path]:
    cm = np.asarray(confusion_matrix)
    fig, ax = _figure(config)
    im = ax.imshow(cm, cmap=pal.sequential_blue_cmap())
    fig.colorbar(im, ax=ax, label="Count")
    ax.set_xticks(range(len(labels)), labels, rotation=45, ha="right")
    ax.set_yticks(range(len(labels)), labels)
    ax.set_xlabel("Predicted")
    ax.set_ylabel("True")
    ax.set_title("Confusion Matrix")
    threshold = cm.max() / 2 if cm.size else 0
    for i in range(cm.shape[0]):
        for j in range(cm.shape[1]):
            color = pal.CHART_SURFACE if cm[i, j] > threshold else pal.INK_PRIMARY
            ax.text(j, i, str(cm[i, j]), ha="center", va="center", color=color, fontsize=8)
    return save_figure(fig, path_stem, config)


def plot_roc_curves(
    y_true_idx: np.ndarray, prob_matrix: np.ndarray, labels: list[str], path_stem: Path, config: PlotsConfig
) -> list[Path]:
    fig, ax = _figure(config)
    for i, label in enumerate(labels):
        binary_true = (y_true_idx == i).astype(int)
        if binary_true.sum() == 0 or binary_true.sum() == len(binary_true):
            continue
        fpr, tpr, _ = roc_curve(binary_true, prob_matrix[:, i])
        ax.plot(fpr, tpr, color=pal.categorical(i), linewidth=1.5, label=f"{label} (AUC={auc(fpr, tpr):.2f})")
    ax.plot([0, 1], [0, 1], color=pal.AXIS_LINE, linestyle="--", linewidth=1.0)
    ax.set_xlabel("False Positive Rate")
    ax.set_ylabel("True Positive Rate")
    ax.set_title("ROC Curves (one-vs-rest)")
    ax.legend(frameon=False, fontsize=8)
    return save_figure(fig, path_stem, config)


def plot_precision_recall_curves(
    y_true_idx: np.ndarray, prob_matrix: np.ndarray, labels: list[str], path_stem: Path, config: PlotsConfig
) -> list[Path]:
    fig, ax = _figure(config)
    for i, label in enumerate(labels):
        binary_true = (y_true_idx == i).astype(int)
        if binary_true.sum() == 0:
            continue
        precision, recall, _ = precision_recall_curve(binary_true, prob_matrix[:, i])
        ax.plot(recall, precision, color=pal.categorical(i), linewidth=1.5, label=label)
    ax.set_xlabel("Recall")
    ax.set_ylabel("Precision")
    ax.set_title("Precision-Recall Curves (one-vs-rest)")
    ax.legend(frameon=False, fontsize=8)
    return save_figure(fig, path_stem, config)


def plot_training_curves(history: TrainingHistory, path_stem: Path, config: PlotsConfig) -> list[Path]:
    fig, ax_loss = _figure(config)
    epochs = [e.epoch for e in history.epochs]
    ax_loss.plot(epochs, [e.train_loss for e in history.epochs], color=pal.categorical(0), label="Train loss")
    ax_loss.plot(epochs, [e.val_loss for e in history.epochs], color=pal.categorical(1), label="Val loss")
    ax_loss.set_xlabel("Epoch")
    ax_loss.set_ylabel("Loss")

    ax_acc = ax_loss.twinx()
    ax_acc.plot(
        epochs, [e.train_accuracy for e in history.epochs], color=pal.categorical(2), linestyle="--", label="Train acc"
    )
    ax_acc.plot(
        epochs, [e.val_accuracy for e in history.epochs], color=pal.categorical(3), linestyle="--", label="Val acc"
    )
    ax_acc.set_ylabel("Accuracy")
    ax_acc.grid(False)

    lines = list(ax_loss.get_lines()) + list(ax_acc.get_lines())
    labels = [line.get_label() for line in lines]
    ax_loss.legend(handles=lines, labels=labels, frameon=False, fontsize=8, loc="upper right")
    ax_loss.set_title("Training Curves")
    return save_figure(fig, path_stem, config)


def plot_embedding(
    features: np.ndarray, labels: list[str], path_stem: Path, config: PlotsConfig, method: str = "tsne"
) -> list[Path]:
    """2-D embedding of penultimate-layer features, colored by device label.

    Only ``method="tsne"`` (scikit-learn) is implemented — ``umap-learn``
    isn't a project dependency, so ``method="umap"`` raises ``NotImplementedError``.
    """
    if method != "tsne":
        raise NotImplementedError(f"embedding method {method!r} not available (only 'tsne' is installed)")

    from sklearn.manifold import TSNE

    perplexity = min(30, max(2, features.shape[0] // 4))
    coords = TSNE(n_components=2, perplexity=perplexity, init="pca", random_state=0).fit_transform(features)

    fig, ax = _figure(config)
    unique_labels = sorted(set(labels))
    for i, label in enumerate(unique_labels):
        mask = np.array([lbl == label for lbl in labels])
        ax.scatter(coords[mask, 0], coords[mask, 1], color=pal.categorical(i), label=label, s=12, alpha=0.8)
    ax.set_xlabel("Component 1")
    ax.set_ylabel("Component 2")
    ax.set_title("t-SNE Embedding")
    ax.legend(frameon=False, fontsize=8, markerscale=1.5)
    return save_figure(fig, path_stem, config)
