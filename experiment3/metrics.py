"""Shared classification metrics used by Phase G4 (validation) and Phase G6 (evaluation)."""

from __future__ import annotations

import numpy as np
from sklearn.metrics import (
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
    roc_curve,
)
from sklearn.preprocessing import label_binarize


def per_class_accuracy(y_true: np.ndarray, y_pred: np.ndarray, num_classes: int) -> list[float]:
    accs = []
    for c in range(num_classes):
        mask = y_true == c
        if mask.sum() == 0:
            accs.append(float("nan"))
        else:
            accs.append(float((y_pred[mask] == c).mean()))
    return accs


def compute_classification_metrics(
    y_true: np.ndarray,
    y_pred: np.ndarray,
    class_names: list[str],
) -> dict:
    """Accuracy, macro/per-class precision-recall-F1, and confusion matrix."""
    y_true = np.asarray(y_true)
    y_pred = np.asarray(y_pred)
    num_classes = len(class_names)
    labels = list(range(num_classes))

    accuracy = float((y_true == y_pred).mean()) if len(y_true) else 0.0

    precision_macro = float(precision_score(y_true, y_pred, labels=labels, average="macro", zero_division=0))
    recall_macro = float(recall_score(y_true, y_pred, labels=labels, average="macro", zero_division=0))
    f1_macro = float(f1_score(y_true, y_pred, labels=labels, average="macro", zero_division=0))

    precision_pc = precision_score(y_true, y_pred, labels=labels, average=None, zero_division=0)
    recall_pc = recall_score(y_true, y_pred, labels=labels, average=None, zero_division=0)
    f1_pc = f1_score(y_true, y_pred, labels=labels, average=None, zero_division=0)

    cm = confusion_matrix(y_true, y_pred, labels=labels)

    return {
        "accuracy": accuracy,
        "precision_macro": precision_macro,
        "recall_macro": recall_macro,
        "f1_macro": f1_macro,
        "precision_per_class": {class_names[i]: float(precision_pc[i]) for i in labels},
        "recall_per_class": {class_names[i]: float(recall_pc[i]) for i in labels},
        "f1_per_class": {class_names[i]: float(f1_pc[i]) for i in labels},
        "per_class_accuracy": {class_names[i]: acc for i, acc in enumerate(per_class_accuracy(y_true, y_pred, num_classes))},
        "confusion_matrix": cm.tolist(),
        "class_names": class_names,
    }


def compute_roc_curves(y_true: np.ndarray, y_proba: np.ndarray, class_names: list[str]) -> dict:
    """One-vs-rest ROC curve (fpr/tpr/auc) for each class."""
    from sklearn.metrics import auc as auc_fn

    num_classes = len(class_names)
    y_true = np.asarray(y_true)
    y_proba = np.asarray(y_proba)

    if num_classes == 2:
        y_bin = np.zeros((len(y_true), 2))
        y_bin[:, 1] = y_true
        y_bin[:, 0] = 1 - y_true
    else:
        y_bin = label_binarize(y_true, classes=list(range(num_classes)))

    curves = {}
    for i, name in enumerate(class_names):
        if y_bin[:, i].sum() == 0 or y_bin[:, i].sum() == len(y_bin):
            fpr, tpr, roc_auc = [0.0, 1.0], [0.0, 1.0], float("nan")
        else:
            fpr, tpr, _ = roc_curve(y_bin[:, i], y_proba[:, i])
            roc_auc = float(auc_fn(fpr, tpr))
            fpr, tpr = fpr.tolist(), tpr.tolist()
        curves[name] = {"fpr": fpr, "tpr": tpr, "auc": roc_auc}
    return curves
