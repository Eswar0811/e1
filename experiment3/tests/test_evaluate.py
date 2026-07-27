from __future__ import annotations

from pathlib import Path

from experiment3.dataset import load_config
from experiment3.evaluate import evaluate
from experiment3.train import train


def test_evaluate_produces_metrics_and_report(tiny_train_config, tmp_path):
    train(tiny_train_config)
    config = load_config(tiny_train_config)
    checkpoint = Path(config["checkpoint_path"]) / config["best_model_name"]
    report_dir = tmp_path / "reports"

    metrics = evaluate(checkpoint, split="test", report_dir=report_dir, make_plots=True)

    assert 0.0 <= metrics["accuracy"] <= 1.0
    assert set(metrics["class_names"]) == {"node1", "node2", "node3"}
    assert "confusion_matrix" in metrics
    assert "roc" in metrics
    for name in metrics["class_names"]:
        assert 0.0 <= metrics["per_class_accuracy"][name] <= 1.0 or metrics["per_class_accuracy"][name] != metrics["per_class_accuracy"][name]

    assert (report_dir / "evaluation_test.json").exists()
    assert (report_dir / "confusion_matrix_test.png").exists()
    assert (report_dir / "roc_curves_test.png").exists()


def test_evaluate_rejects_unknown_split(tiny_train_config, tmp_path):
    train(tiny_train_config)
    config = load_config(tiny_train_config)
    checkpoint = Path(config["checkpoint_path"]) / config["best_model_name"]

    import pytest

    with pytest.raises(ValueError):
        evaluate(checkpoint, split="bogus", report_dir=tmp_path / "reports")
