"""CSV/JSON/SQLite export of :class:`EvaluationMetrics` (Phase F8)."""

from __future__ import annotations

import csv
import json
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path

from rf_pipeline.evaluation.db import insert_evaluation_run
from rf_pipeline.evaluation.metrics import EvaluationMetrics
from rf_pipeline.inference.engine import PredictionResult


def export_metrics_json(metrics: EvaluationMetrics, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(asdict(metrics), indent=2), encoding="utf-8")


def export_metrics_csv(metrics: EvaluationMetrics, path: Path) -> None:
    """One summary row (scalar metrics only — the confusion matrix goes in the JSON export)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = [
        "accuracy",
        "precision_macro",
        "recall_macro",
        "f1_macro",
        "roc_auc_macro",
        "mean_latency_ms",
        "p95_latency_ms",
        "num_samples",
    ]
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerow({name: getattr(metrics, name) for name in fieldnames})


def export_metrics_sqlite(
    metrics: EvaluationMetrics,
    results: list[PredictionResult],
    path: Path,
    run_id: str,
    dataset_name: str,
    model_architecture: str,
) -> None:
    insert_evaluation_run(
        path,
        run_id=run_id,
        created_at=datetime.now(UTC).isoformat(),
        dataset_name=dataset_name,
        model_architecture=model_architecture,
        metrics=metrics,
        results=results,
    )
