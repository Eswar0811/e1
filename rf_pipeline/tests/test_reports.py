from __future__ import annotations

from pathlib import Path

from rf_pipeline.config.schema import PlotsConfig
from rf_pipeline.evaluation.metrics import compute_metrics
from rf_pipeline.inference.engine import PredictionResult
from rf_pipeline.reports.generator import generate_run_report
from rf_pipeline.training.trainer import EpochMetrics, TrainingHistory


def _results() -> list[PredictionResult]:
    return [
        PredictionResult("a", 0.9, {"a": 0.9, "b": 0.1}, latency_ms=1.0, true_label="a"),
        PredictionResult("b", 0.8, {"a": 0.2, "b": 0.8}, latency_ms=1.0, true_label="b"),
        PredictionResult("a", 0.6, {"a": 0.6, "b": 0.4}, latency_ms=1.0, true_label="b"),
    ]


def test_generate_run_report_writes_markdown_and_figures(tmp_path: Path):
    results = _results()
    metrics = compute_metrics(results, labels=["a", "b"])
    history = TrainingHistory(epochs=[EpochMetrics(0, 1.0, 0.5, 0.9, 0.5, 1e-3)], best_val_loss=0.9, best_epoch=0)
    plots_config = PlotsConfig(dpi=300, formats=["png"], figure_width_in=2.0, figure_height_in=2.0)

    paths = generate_run_report(
        "run-test", metrics, results, history, tmp_path, plots_config, "synthetic-v1", "lightweight_cnn"
    )

    assert paths.markdown.exists()
    text = paths.markdown.read_text()
    assert "run-test" in text
    assert "Accuracy" in text
    assert len(paths.figures) >= 3
    assert all(p.exists() for p in paths.figures)


def test_generate_run_report_without_history_skips_training_curves(tmp_path: Path):
    results = _results()
    metrics = compute_metrics(results, labels=["a", "b"])
    plots_config = PlotsConfig(dpi=300, formats=["png"], figure_width_in=2.0, figure_height_in=2.0)

    paths = generate_run_report(
        "run-test2", metrics, results, None, tmp_path, plots_config, "synthetic-v1", "lightweight_cnn"
    )
    assert not any("training_curves" in p.name for p in paths.figures)
