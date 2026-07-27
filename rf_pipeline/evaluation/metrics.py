"""Evaluation metrics computed from a batch of :class:`PredictionResult` (Phase F8)."""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
from sklearn.metrics import accuracy_score, confusion_matrix, precision_recall_fscore_support, roc_auc_score

from rf_pipeline.inference.engine import PredictionResult


@dataclass(slots=True)
class EvaluationMetrics:
    accuracy: float
    precision_macro: float
    recall_macro: float
    f1_macro: float
    roc_auc_macro: float | None
    confusion_matrix: list[list[int]]
    labels: list[str]
    per_label_accuracy: dict[str, float] = field(default_factory=dict)
    mean_latency_ms: float = 0.0
    p95_latency_ms: float = 0.0
    num_samples: int = 0


def compute_metrics(results: list[PredictionResult], labels: list[str]) -> EvaluationMetrics:
    if not results:
        raise ValueError("compute_metrics requires at least one PredictionResult")

    y_true = [r.true_label for r in results]
    y_pred = [r.predicted_label for r in results]
    if any(t is None for t in y_true):
        raise ValueError("every PredictionResult must have a true_label to compute evaluation metrics")

    accuracy = float(accuracy_score(y_true, y_pred))
    precision, recall, f1, _ = precision_recall_fscore_support(
        y_true, y_pred, labels=labels, average="macro", zero_division=0
    )
    cm = confusion_matrix(y_true, y_pred, labels=labels)

    per_label_accuracy: dict[str, float] = {}
    for label in labels:
        indices = [i for i, t in enumerate(y_true) if t == label]
        if not indices:
            continue
        correct = sum(1 for i in indices if y_pred[i] == label)
        per_label_accuracy[label] = correct / len(indices)

    roc_auc: float | None
    try:
        label_index = {label: i for i, label in enumerate(labels)}
        y_true_idx = [label_index[t] for t in y_true]  # type: ignore[index]
        prob_matrix = np.array([[r.probabilities.get(label, 0.0) for label in labels] for r in results])
        if len(labels) == 2:
            roc_auc = float(roc_auc_score(y_true_idx, prob_matrix[:, 1]))
        else:
            roc_auc = float(roc_auc_score(y_true_idx, prob_matrix, multi_class="ovr", labels=list(range(len(labels)))))
    except ValueError:
        roc_auc = None  # e.g. a class absent from this particular batch

    latencies = np.array([r.latency_ms for r in results])

    return EvaluationMetrics(
        accuracy=accuracy,
        precision_macro=float(precision),
        recall_macro=float(recall),
        f1_macro=float(f1),
        roc_auc_macro=roc_auc,
        confusion_matrix=cm.tolist(),
        labels=labels,
        per_label_accuracy=per_label_accuracy,
        mean_latency_ms=float(latencies.mean()),
        p95_latency_ms=float(np.percentile(latencies, 95)),
        num_samples=len(results),
    )
