from __future__ import annotations

import numpy as np

from experiment3.metrics import compute_classification_metrics, compute_roc_curves, per_class_accuracy

CLASS_NAMES = ["node1", "node2", "node3"]


def test_perfect_predictions_score_one():
    y_true = np.array([0, 1, 2, 0, 1, 2])
    y_pred = y_true.copy()
    metrics = compute_classification_metrics(y_true, y_pred, CLASS_NAMES)

    assert metrics["accuracy"] == 1.0
    assert metrics["precision_macro"] == 1.0
    assert metrics["recall_macro"] == 1.0
    assert metrics["f1_macro"] == 1.0
    assert np.array(metrics["confusion_matrix"]).trace() == len(y_true)


def test_known_confusion_matrix():
    y_true = np.array([0, 0, 1, 1, 2, 2])
    y_pred = np.array([0, 1, 1, 1, 2, 0])
    metrics = compute_classification_metrics(y_true, y_pred, CLASS_NAMES)

    cm = np.array(metrics["confusion_matrix"])
    assert cm[0].tolist() == [1, 1, 0]
    assert cm[1].tolist() == [0, 2, 0]
    assert cm[2].tolist() == [1, 0, 1]
    assert metrics["accuracy"] == 4 / 6


def test_per_class_accuracy_handles_missing_class():
    y_true = np.array([0, 0, 1])
    y_pred = np.array([0, 1, 1])
    accs = per_class_accuracy(y_true, y_pred, num_classes=3)
    assert accs[0] == 0.5
    assert accs[1] == 1.0
    assert accs[2] != accs[2]  # NaN: class 2 never appears in y_true


def test_roc_curves_perfect_separation_has_auc_one():
    y_true = np.array([0, 0, 1, 1, 2, 2])
    y_proba = np.array(
        [
            [0.9, 0.05, 0.05],
            [0.8, 0.1, 0.1],
            [0.1, 0.85, 0.05],
            [0.05, 0.9, 0.05],
            [0.05, 0.05, 0.9],
            [0.1, 0.1, 0.8],
        ]
    )
    roc = compute_roc_curves(y_true, y_proba, CLASS_NAMES)
    for name in CLASS_NAMES:
        assert roc[name]["auc"] == 1.0
