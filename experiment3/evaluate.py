"""Phase G6 -- full evaluation: confusion matrix, accuracy, precision/recall/F1,
ROC curves, and per-class accuracy for a trained checkpoint.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import torch

from experiment3.dataset import get_dataloaders, load_dataset_splits
from experiment3.infer import load_checkpoint
from experiment3.metrics import compute_classification_metrics, compute_roc_curves

DEFAULT_CHECKPOINT = Path(__file__).parent / "runs" / "checkpoints" / "best_model.pt"
DEFAULT_REPORT_DIR = Path(__file__).parent / "runs" / "reports"


@torch.no_grad()
def collect_predictions(model, loader, device: torch.device) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Run the model over ``loader``; returns (y_true, y_pred, y_proba)."""
    model.eval()
    all_labels, all_preds, all_probs = [], [], []

    for images, labels in loader:
        images = images.to(device)
        probs = model.predict_proba(images)
        preds = probs.argmax(dim=1)

        all_labels.extend(labels.tolist())
        all_preds.extend(preds.cpu().tolist())
        all_probs.extend(probs.cpu().tolist())

    return np.array(all_labels), np.array(all_preds), np.array(all_probs)


def evaluate(
    checkpoint_path: str | Path = DEFAULT_CHECKPOINT,
    split: str = "test",
    report_dir: str | Path = DEFAULT_REPORT_DIR,
    make_plots: bool = True,
) -> dict:
    model, idx_to_class, config, device = load_checkpoint(checkpoint_path)
    class_names = [idx_to_class[i] for i in sorted(idx_to_class)]

    split_cfg = config.get("split", {})
    splits, _ = load_dataset_splits(
        dataset_root=config["dataset_root"],
        class_names=class_names,
        image_size=config.get("image_size", 128),
        grayscale=config.get("grayscale", True),
        train_ratio=split_cfg.get("train", 0.7),
        val_ratio=split_cfg.get("val", 0.15),
        test_ratio=split_cfg.get("test", 0.15),
        seed=split_cfg.get("seed", 42),
    )
    loaders = get_dataloaders(splits, batch_size=config.get("batch_size", 8), num_workers=0)

    if split not in loaders:
        raise ValueError(f"Unknown split '{split}', expected one of {list(loaders)}")

    y_true, y_pred, y_proba = collect_predictions(model, loaders[split], device)

    metrics = compute_classification_metrics(y_true, y_pred, class_names)
    roc = compute_roc_curves(y_true, y_proba, class_names)
    metrics["roc"] = roc
    metrics["split"] = split
    metrics["num_samples"] = int(len(y_true))

    report_dir = Path(report_dir)
    report_dir.mkdir(parents=True, exist_ok=True)
    report_path = report_dir / f"evaluation_{split}.json"
    with open(report_path, "w") as f:
        json.dump(metrics, f, indent=2)
    print(f"Evaluation report written to {report_path}")

    if make_plots:
        from experiment3.visualization import plot_confusion_matrix, plot_roc_curves

        plot_confusion_matrix(
            np.array(metrics["confusion_matrix"]), class_names, report_dir / f"confusion_matrix_{split}.png"
        )
        plot_roc_curves(roc, report_dir / f"roc_curves_{split}.png")

    print(f"Accuracy: {metrics['accuracy']:.4f}  Precision(macro): {metrics['precision_macro']:.4f}  "
          f"Recall(macro): {metrics['recall_macro']:.4f}  F1(macro): {metrics['f1_macro']:.4f}")

    return metrics


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate a trained Experiment 3 checkpoint.")
    parser.add_argument("--checkpoint", type=str, default=str(DEFAULT_CHECKPOINT))
    parser.add_argument("--split", type=str, default="test", choices=["train", "val", "test"])
    parser.add_argument("--report-dir", type=str, default=str(DEFAULT_REPORT_DIR))
    parser.add_argument("--no-plots", action="store_true")
    args = parser.parse_args()

    evaluate(args.checkpoint, args.split, args.report_dir, make_plots=not args.no_plots)


if __name__ == "__main__":
    main()
