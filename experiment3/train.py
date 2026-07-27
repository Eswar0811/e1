"""Phase G3/G4 -- training engine with validation, early stopping, and checkpointing.

Trains RFFingerprintCNN (cnn_model.py) on the spectrogram splits produced by
dataset.py. GPU (CUDA or Apple MPS) is used automatically when available,
with CPU fallback. Every epoch logs validation loss/accuracy/precision/
recall/F1 to TensorBoard and to a JSON history file, and saves the best
checkpoint by validation loss plus a rolling "last" checkpoint.
"""

from __future__ import annotations

import argparse
import json
import random
import sys
import time
from pathlib import Path

import numpy as np
import torch
import torch.nn as nn
from torch.utils.tensorboard import SummaryWriter

from experiment3.cnn_model import build_model
from experiment3.dataset import compute_class_weights, get_dataloaders, load_config, load_dataset_splits
from experiment3.metrics import compute_classification_metrics

DEFAULT_CONFIG_PATH = Path(__file__).parent / "configs" / "train.yaml"


def set_seed(seed: int) -> None:
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    torch.cuda.manual_seed_all(seed)


def get_device(device_cfg: str = "auto") -> torch.device:
    if device_cfg != "auto":
        return torch.device(device_cfg)
    if torch.cuda.is_available():
        return torch.device("cuda")
    if torch.backends.mps.is_available():
        return torch.device("mps")
    return torch.device("cpu")


def build_optimizer(model: nn.Module, config: dict) -> torch.optim.Optimizer:
    name = config.get("optimizer", "adam").lower()
    lr = config.get("learning_rate", 1e-3)
    wd = config.get("weight_decay", 0.0)
    if name == "adam":
        return torch.optim.Adam(model.parameters(), lr=lr, weight_decay=wd)
    if name == "sgd":
        return torch.optim.SGD(model.parameters(), lr=lr, momentum=0.9, weight_decay=wd)
    raise ValueError(f"Unsupported optimizer: {name}")


def build_scheduler(optimizer: torch.optim.Optimizer, config: dict):
    sched_cfg = config.get("scheduler") or {}
    name = sched_cfg.get("name", "reduce_on_plateau").lower()
    if name in ("none", ""):
        return None
    if name == "reduce_on_plateau":
        return torch.optim.lr_scheduler.ReduceLROnPlateau(
            optimizer,
            mode=sched_cfg.get("mode", "min"),
            factor=sched_cfg.get("factor", 0.5),
            patience=sched_cfg.get("patience", 5),
            min_lr=sched_cfg.get("min_lr", 1e-6),
        )
    if name == "cosine":
        return torch.optim.lr_scheduler.CosineAnnealingLR(
            optimizer, T_max=sched_cfg.get("t_max", config.get("epochs", 50))
        )
    if name == "step":
        return torch.optim.lr_scheduler.StepLR(
            optimizer, step_size=sched_cfg.get("step_size", 10), gamma=sched_cfg.get("gamma", 0.5)
        )
    raise ValueError(f"Unsupported scheduler: {name}")


class EarlyStopping:
    """Stops training when a monitored metric stops improving."""

    def __init__(self, patience: int = 15, min_delta: float = 1e-4, mode: str = "min"):
        self.patience = patience
        self.min_delta = min_delta
        self.mode = mode
        self.best: float | None = None
        self.counter = 0
        self.should_stop = False

    def step(self, value: float) -> bool:
        """Update with the latest metric value. Returns True if it's a new best."""
        is_better = (
            self.best is None
            or (self.mode == "min" and value < self.best - self.min_delta)
            or (self.mode == "max" and value > self.best + self.min_delta)
        )
        if is_better:
            self.best = value
            self.counter = 0
            return True

        self.counter += 1
        if self.counter >= self.patience:
            self.should_stop = True
        return False


def run_epoch(
    model: nn.Module,
    loader,
    criterion,
    device: torch.device,
    optimizer: torch.optim.Optimizer | None,
    class_names: list[str],
) -> tuple[float, dict]:
    """Run one pass over ``loader``. Trains if ``optimizer`` is given, else evaluates."""
    is_train = optimizer is not None
    model.train(is_train)

    total_loss = 0.0
    all_preds: list[int] = []
    all_labels: list[int] = []

    torch.set_grad_enabled(is_train)
    for images, labels in loader:
        images = images.to(device)
        labels = labels.to(device)

        if is_train:
            optimizer.zero_grad()

        outputs = model(images)
        loss = criterion(outputs, labels)

        if is_train:
            loss.backward()
            optimizer.step()

        total_loss += loss.item() * images.size(0)
        preds = outputs.argmax(dim=1)
        all_preds.extend(preds.cpu().tolist())
        all_labels.extend(labels.cpu().tolist())
    torch.set_grad_enabled(True)

    avg_loss = total_loss / max(1, len(loader.dataset))
    metrics = compute_classification_metrics(np.array(all_labels), np.array(all_preds), class_names)
    return avg_loss, metrics


def train(config_path: str | Path = DEFAULT_CONFIG_PATH) -> dict:
    config = load_config(config_path)
    set_seed(config.get("seed", 42))

    device = get_device(config.get("device", "auto"))
    print(f"Using device: {device}")

    class_names = config["class_names"]
    split_cfg = config.get("split", {})
    splits, class_to_idx = load_dataset_splits(
        dataset_root=config["dataset_root"],
        class_names=class_names,
        image_size=config.get("image_size", 128),
        grayscale=config.get("grayscale", True),
        train_ratio=split_cfg.get("train", 0.7),
        val_ratio=split_cfg.get("val", 0.15),
        test_ratio=split_cfg.get("test", 0.15),
        seed=split_cfg.get("seed", 42),
    )
    print("Split sizes: " + ", ".join(f"{name}={len(ds)}" for name, ds in splits.items()))

    loaders = get_dataloaders(splits, batch_size=config.get("batch_size", 8), num_workers=config.get("num_workers", 0))

    model = build_model(config).to(device)

    if config.get("class_weighted_loss", True):
        weights = compute_class_weights(splits["train"].samples, len(class_names))
        print(
            "Class weights (inverse train-split frequency): "
            + ", ".join(f"{n}={w:.3f}" for n, w in zip(class_names, weights))
        )
        criterion = nn.CrossEntropyLoss(weight=torch.tensor(weights, dtype=torch.float32, device=device))
    else:
        criterion = nn.CrossEntropyLoss()

    optimizer = build_optimizer(model, config)
    scheduler = build_scheduler(optimizer, config)

    es_cfg = config.get("early_stopping", {})
    es_metric = es_cfg.get("metric", "val_loss")
    es_mode = "min" if "loss" in es_metric else "max"
    early_stopping = EarlyStopping(
        patience=es_cfg.get("patience", 15),
        min_delta=es_cfg.get("min_delta", 1e-4),
        mode=es_mode,
    )

    checkpoint_dir = Path(config.get("checkpoint_path", "experiment3/runs/checkpoints"))
    checkpoint_dir.mkdir(parents=True, exist_ok=True)
    best_path = checkpoint_dir / config.get("best_model_name", "best_model.pt")
    last_path = checkpoint_dir / config.get("last_model_name", "last_model.pt")

    log_dir = Path(config.get("log_dir", "experiment3/runs/tensorboard")) / time.strftime("%Y%m%d-%H%M%S")
    log_dir.mkdir(parents=True, exist_ok=True)
    writer = SummaryWriter(log_dir=str(log_dir))

    history: list[dict] = []
    epochs = config.get("epochs", 50)

    for epoch in range(1, epochs + 1):
        train_loss, train_metrics = run_epoch(model, loaders["train"], criterion, device, optimizer, class_names)
        val_loss, val_metrics = run_epoch(model, loaders["val"], criterion, device, None, class_names)

        if scheduler is not None:
            if isinstance(scheduler, torch.optim.lr_scheduler.ReduceLROnPlateau):
                scheduler.step(val_loss)
            else:
                scheduler.step()

        current_lr = optimizer.param_groups[0]["lr"]

        writer.add_scalar("Loss/train", train_loss, epoch)
        writer.add_scalar("Loss/val", val_loss, epoch)
        writer.add_scalar("Accuracy/train", train_metrics["accuracy"], epoch)
        writer.add_scalar("Accuracy/val", val_metrics["accuracy"], epoch)
        writer.add_scalar("Precision/val_macro", val_metrics["precision_macro"], epoch)
        writer.add_scalar("Recall/val_macro", val_metrics["recall_macro"], epoch)
        writer.add_scalar("F1/val_macro", val_metrics["f1_macro"], epoch)
        writer.add_scalar("LearningRate", current_lr, epoch)

        print(
            f"Epoch {epoch:03d}/{epochs} | "
            f"train_loss={train_loss:.4f} train_acc={train_metrics['accuracy']:.4f} | "
            f"val_loss={val_loss:.4f} val_acc={val_metrics['accuracy']:.4f} "
            f"val_f1={val_metrics['f1_macro']:.4f} | lr={current_lr:.6f}"
        )

        epoch_record = {
            "epoch": epoch,
            "train_loss": train_loss,
            "train_accuracy": train_metrics["accuracy"],
            "val_loss": val_loss,
            "val_accuracy": val_metrics["accuracy"],
            "val_precision_macro": val_metrics["precision_macro"],
            "val_recall_macro": val_metrics["recall_macro"],
            "val_f1_macro": val_metrics["f1_macro"],
            "lr": current_lr,
        }
        history.append(epoch_record)

        monitored_value = (
            val_loss if es_metric == "val_loss" else val_metrics.get(es_metric.replace("val_", ""), val_loss)
        )
        is_best = early_stopping.step(monitored_value)

        checkpoint = {
            "epoch": epoch,
            "model_state_dict": model.state_dict(),
            "optimizer_state_dict": optimizer.state_dict(),
            "class_to_idx": class_to_idx,
            "config": config,
            "val_loss": val_loss,
            "val_metrics": val_metrics,
        }
        torch.save(checkpoint, last_path)

        if is_best:
            torch.save(checkpoint, best_path)
            print(f"  -> new best model saved ({es_metric}={monitored_value:.4f})")

        if early_stopping.should_stop:
            print(f"Early stopping triggered at epoch {epoch} (no improvement in {es_metric}).")
            break

    writer.close()

    history_path = checkpoint_dir / "history.json"
    with open(history_path, "w") as f:
        json.dump(history, f, indent=2)

    print("\nTraining finished.")
    print(f"Best checkpoint: {best_path}")
    print(f"History:         {history_path}")

    return {"history": history, "best_checkpoint": str(best_path), "last_checkpoint": str(last_path)}


def main() -> None:
    parser = argparse.ArgumentParser(description="Train the Experiment 3 RF fingerprint CNN.")
    parser.add_argument("--config", type=str, default=str(DEFAULT_CONFIG_PATH), help="Path to train.yaml")
    args = parser.parse_args()
    train(args.config)


if __name__ == "__main__":
    sys.exit(main() or 0)
