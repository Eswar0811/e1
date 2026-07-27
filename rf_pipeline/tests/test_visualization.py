from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from rf_pipeline.config.schema import PlotsConfig
from rf_pipeline.training.trainer import EpochMetrics, TrainingHistory
from rf_pipeline.visualization.plots import (
    plot_confusion_matrix,
    plot_embedding,
    plot_iq_waveform,
    plot_log_spectrogram,
    plot_precision_recall_curves,
    plot_roc_curves,
    plot_spectrogram,
    plot_training_curves,
    save_figure,
)


@pytest.fixture
def small_plots_config() -> PlotsConfig:
    return PlotsConfig(dpi=300, formats=["png"], figure_width_in=3.0, figure_height_in=2.0)


def test_plot_iq_waveform_writes_file(tmp_path: Path, small_plots_config, one_recording):
    paths = plot_iq_waveform(one_recording.samples, one_recording.sample_rate_hz, tmp_path / "wave", small_plots_config)
    assert all(p.exists() and p.stat().st_size > 0 for p in paths)


def test_plot_spectrogram_and_log_spectrogram(tmp_path: Path, small_plots_config):
    spec = np.random.default_rng(0).random((32, 10)).astype(np.float32)
    for fn, name in ((plot_spectrogram, "spec"), (plot_log_spectrogram, "logspec")):
        paths = fn(spec, tmp_path / name, small_plots_config)
        assert all(p.exists() for p in paths)


def test_plot_confusion_matrix(tmp_path: Path, small_plots_config):
    paths = plot_confusion_matrix([[3, 1], [0, 4]], ["a", "b"], tmp_path / "cm", small_plots_config)
    assert all(p.exists() for p in paths)


def test_plot_roc_and_pr_curves(tmp_path: Path, small_plots_config):
    rng = np.random.default_rng(1)
    y_true_idx = rng.integers(0, 2, 40)
    probs = rng.dirichlet(np.ones(2), size=40)
    labels = ["a", "b"]
    assert all(p.exists() for p in plot_roc_curves(y_true_idx, probs, labels, tmp_path / "roc", small_plots_config))
    assert all(
        p.exists() for p in plot_precision_recall_curves(y_true_idx, probs, labels, tmp_path / "pr", small_plots_config)
    )


def test_plot_training_curves(tmp_path: Path, small_plots_config):
    history = TrainingHistory(
        epochs=[EpochMetrics(0, 1.0, 0.4, 0.9, 0.5, 1e-3), EpochMetrics(1, 0.8, 0.6, 0.7, 0.65, 1e-3)],
        best_val_loss=0.7,
        best_epoch=1,
    )
    paths = plot_training_curves(history, tmp_path / "curves", small_plots_config)
    assert all(p.exists() for p in paths)


def test_plot_embedding_tsne(tmp_path: Path, small_plots_config):
    features = np.random.default_rng(2).standard_normal((20, 8))
    labels = ["a"] * 10 + ["b"] * 10
    paths = plot_embedding(features, labels, tmp_path / "emb", small_plots_config)
    assert all(p.exists() for p in paths)


def test_plot_embedding_umap_not_implemented(tmp_path: Path, small_plots_config):
    features = np.random.default_rng(3).standard_normal((10, 4))
    with pytest.raises(NotImplementedError):
        plot_embedding(features, ["a"] * 10, tmp_path / "emb", small_plots_config, method="umap")


def test_save_figure_writes_every_configured_format(tmp_path: Path):
    import matplotlib.pyplot as plt

    config = PlotsConfig(dpi=300, formats=["png", "svg"], figure_width_in=2.0, figure_height_in=2.0)
    fig, ax = plt.subplots()
    ax.plot([0, 1], [0, 1])
    paths = save_figure(fig, tmp_path / "fig", config)
    assert {p.suffix for p in paths} == {".png", ".svg"}
