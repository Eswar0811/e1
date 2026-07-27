"""SQLite persistence for evaluation runs (Phase F8) — plain ``sqlite3``, no ORM."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from rf_pipeline.evaluation.metrics import EvaluationMetrics
from rf_pipeline.inference.engine import PredictionResult

_SCHEMA = """
CREATE TABLE IF NOT EXISTS evaluation_runs (
    run_id TEXT PRIMARY KEY,
    created_at TEXT NOT NULL,
    dataset_name TEXT,
    model_architecture TEXT,
    accuracy REAL,
    precision_macro REAL,
    recall_macro REAL,
    f1_macro REAL,
    roc_auc_macro REAL,
    mean_latency_ms REAL,
    p95_latency_ms REAL,
    num_samples INTEGER,
    confusion_matrix_json TEXT,
    labels_json TEXT
);

CREATE TABLE IF NOT EXISTS predictions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL REFERENCES evaluation_runs(run_id),
    predicted_label TEXT,
    true_label TEXT,
    confidence REAL,
    latency_ms REAL,
    correct INTEGER
);
"""


def init_db(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    try:
        with conn:
            conn.executescript(_SCHEMA)
    finally:
        conn.close()


def insert_evaluation_run(
    path: Path,
    run_id: str,
    created_at: str,
    dataset_name: str,
    model_architecture: str,
    metrics: EvaluationMetrics,
    results: list[PredictionResult],
) -> None:
    init_db(path)
    conn = sqlite3.connect(path)
    try:
        with conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO evaluation_runs (
                    run_id, created_at, dataset_name, model_architecture, accuracy, precision_macro,
                    recall_macro, f1_macro, roc_auc_macro, mean_latency_ms, p95_latency_ms, num_samples,
                    confusion_matrix_json, labels_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    run_id,
                    created_at,
                    dataset_name,
                    model_architecture,
                    metrics.accuracy,
                    metrics.precision_macro,
                    metrics.recall_macro,
                    metrics.f1_macro,
                    metrics.roc_auc_macro,
                    metrics.mean_latency_ms,
                    metrics.p95_latency_ms,
                    metrics.num_samples,
                    json.dumps(metrics.confusion_matrix),
                    json.dumps(metrics.labels),
                ),
            )
            conn.execute("DELETE FROM predictions WHERE run_id = ?", (run_id,))
            conn.executemany(
                "INSERT INTO predictions (run_id, predicted_label, true_label, confidence, latency_ms, correct) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                [
                    (run_id, r.predicted_label, r.true_label, r.confidence, r.latency_ms, int(bool(r.correct)))
                    for r in results
                ],
            )
    finally:
        conn.close()
