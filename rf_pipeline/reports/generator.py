"""Per-run Markdown report generator (Phase F9/F10) — metrics + figures bundled into one directory.

Reuses ``rf_pipeline.visualization.plots`` (never duplicates chart-building
logic) and ``rf_pipeline.evaluation.metrics`` — this module only assembles
what those two already produce into ``reports_dir/<run_id>/report.md`` plus
the figure files it references.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

from rf_pipeline.config.schema import PlotsConfig
from rf_pipeline.evaluation.metrics import EvaluationMetrics
from rf_pipeline.inference.engine import PredictionResult
from rf_pipeline.training.trainer import TrainingHistory
from rf_pipeline.visualization.plots import (
    plot_confusion_matrix,
    plot_precision_recall_curves,
    plot_roc_curves,
    plot_training_curves,
)


@dataclass(slots=True)
class ReportPaths:
    markdown: Path
    figures: list[Path] = field(default_factory=list)


def _dict_to_markdown_table(data: dict[str, Any]) -> str:
    if not data:
        return "_(none)_\n"
    lines = ["| Metric | Value |", "| --- | --- |"]
    for key, value in data.items():
        rendered = f"{value:.4f}" if isinstance(value, float) else str(value)
        lines.append(f"| {key} | {rendered} |")
    return "\n".join(lines) + "\n"


def generate_run_report(
    run_id: str,
    metrics: EvaluationMetrics,
    results: list[PredictionResult],
    history: TrainingHistory | None,
    output_dir: Path,
    plots_config: PlotsConfig,
    dataset_name: str,
    model_architecture: str,
) -> ReportPaths:
    """Writes ``output_dir/report.md`` plus every figure it embeds."""
    output_dir.mkdir(parents=True, exist_ok=True)
    figures: list[Path] = []

    cm_paths = plot_confusion_matrix(
        metrics.confusion_matrix, metrics.labels, output_dir / "confusion_matrix", plots_config
    )
    figures.extend(cm_paths)

    label_index = {label: i for i, label in enumerate(metrics.labels)}
    y_true_idx = np.array([label_index[r.true_label] for r in results])  # type: ignore[index]
    prob_matrix = np.array([[r.probabilities.get(label, 0.0) for label in metrics.labels] for r in results])
    figures.extend(plot_roc_curves(y_true_idx, prob_matrix, metrics.labels, output_dir / "roc_curves", plots_config))
    figures.extend(
        plot_precision_recall_curves(y_true_idx, prob_matrix, metrics.labels, output_dir / "pr_curves", plots_config)
    )

    if history is not None and history.epochs:
        figures.extend(plot_training_curves(history, output_dir / "training_curves", plots_config))

    lines = [
        f"# RF Fingerprinting Run Report: `{run_id}`",
        "",
        f"- **Dataset:** {dataset_name}",
        f"- **Model:** {model_architecture}",
        f"- **Samples evaluated:** {metrics.num_samples}",
        "",
        "## Summary Metrics",
        "",
        _dict_to_markdown_table(
            {
                "Accuracy": metrics.accuracy,
                "Precision (macro)": metrics.precision_macro,
                "Recall (macro)": metrics.recall_macro,
                "F1 (macro)": metrics.f1_macro,
                "ROC-AUC (macro)": metrics.roc_auc_macro if metrics.roc_auc_macro is not None else "n/a",
                "Mean latency (ms)": metrics.mean_latency_ms,
                "p95 latency (ms)": metrics.p95_latency_ms,
            }
        ),
        "",
        "## Per-Device Accuracy",
        "",
        _dict_to_markdown_table(metrics.per_label_accuracy),
        "",
        "## Figures",
        "",
    ]
    for path in figures:
        if path.suffix.lower() == ".png":
            lines.append(f"![{path.stem}]({path.name})")
    lines.append("")

    report_path = output_dir / "report.md"
    report_path.write_text("\n".join(lines), encoding="utf-8")
    return ReportPaths(markdown=report_path, figures=figures)
