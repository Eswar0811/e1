"""Training loop (Phase F6): optimizer/scheduler selection, early stopping, checkpointing, resume."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import torch
from torch import nn
from torch.utils.data import DataLoader

from rf_pipeline.config.schema import LRSchedulerName, OptimizerName, TrainingConfig
from rf_pipeline.models.base import resolve_device
from rf_pipeline.training.callbacks import EarlyStopping


@dataclass(slots=True)
class EpochMetrics:
    epoch: int
    train_loss: float
    train_accuracy: float
    val_loss: float
    val_accuracy: float
    learning_rate: float


@dataclass(slots=True)
class TrainingHistory:
    epochs: list[EpochMetrics] = field(default_factory=list)
    best_val_loss: float = float("inf")
    best_epoch: int = -1
    stopped_early: bool = False


def _build_optimizer(model: nn.Module, config: TrainingConfig) -> torch.optim.Optimizer:
    params = model.parameters()
    if config.optimizer == OptimizerName.ADAM:
        return torch.optim.Adam(params, lr=config.learning_rate, weight_decay=config.weight_decay)
    if config.optimizer == OptimizerName.ADAMW:
        return torch.optim.AdamW(params, lr=config.learning_rate, weight_decay=config.weight_decay)
    if config.optimizer == OptimizerName.SGD:
        return torch.optim.SGD(params, lr=config.learning_rate, weight_decay=config.weight_decay, momentum=0.9)
    raise ValueError(f"unknown optimizer {config.optimizer!r}")


def _build_scheduler(optimizer: torch.optim.Optimizer, config: TrainingConfig) -> Any | None:
    sched = config.lr_scheduler
    if sched.name == LRSchedulerName.NONE:
        return None
    if sched.name == LRSchedulerName.STEP:
        return torch.optim.lr_scheduler.StepLR(optimizer, step_size=sched.step_size, gamma=sched.gamma)
    if sched.name == LRSchedulerName.COSINE:
        return torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=config.epochs)
    if sched.name == LRSchedulerName.PLATEAU:
        return torch.optim.lr_scheduler.ReduceLROnPlateau(
            optimizer, mode="min", patience=sched.patience, factor=sched.gamma
        )
    raise ValueError(f"unknown lr_scheduler {sched.name!r}")


class Trainer:
    """Owns the model/optimizer/scheduler and runs the epoch loop."""

    def __init__(self, model: nn.Module, config: TrainingConfig, checkpoint_dir: Path) -> None:
        self.config = config
        self.device = resolve_device(config.device)
        self.model = model.to(self.device)
        self.optimizer = _build_optimizer(self.model, config)
        self.scheduler = _build_scheduler(self.optimizer, config)
        self.criterion = nn.CrossEntropyLoss()
        self.checkpoint_dir = checkpoint_dir
        self.checkpoint_dir.mkdir(parents=True, exist_ok=True)
        self.early_stopping = EarlyStopping(config.early_stopping)
        self.start_epoch = 0
        self.history = TrainingHistory()

    def _run_epoch(self, loader: DataLoader, train: bool) -> tuple[float, float]:
        self.model.train(train)
        total_loss, total_correct, total_count = 0.0, 0, 0

        context = torch.enable_grad() if train else torch.no_grad()
        with context:
            for inputs, targets in loader:
                inputs = inputs.to(self.device).float()
                targets = targets.to(self.device)

                if train:
                    self.optimizer.zero_grad()
                logits = self.model(inputs)
                loss = self.criterion(logits, targets)
                if train:
                    loss.backward()
                    self.optimizer.step()

                batch_size = targets.shape[0]
                total_loss += float(loss.item()) * batch_size
                total_correct += int((logits.argmax(dim=1) == targets).sum().item())
                total_count += batch_size

        avg_loss = total_loss / max(total_count, 1)
        accuracy = total_correct / max(total_count, 1)
        return avg_loss, accuracy

    def fit(self, train_loader: DataLoader, val_loader: DataLoader) -> TrainingHistory:
        for epoch in range(self.start_epoch, self.config.epochs):
            train_loss, train_acc = self._run_epoch(train_loader, train=True)
            val_loss, val_acc = self._run_epoch(val_loader, train=False)

            if isinstance(self.scheduler, torch.optim.lr_scheduler.ReduceLROnPlateau):
                self.scheduler.step(val_loss)
            elif self.scheduler is not None:
                self.scheduler.step()

            current_lr = self.optimizer.param_groups[0]["lr"]
            self.history.epochs.append(EpochMetrics(epoch, train_loss, train_acc, val_loss, val_acc, current_lr))

            if val_loss < self.history.best_val_loss:
                self.history.best_val_loss = val_loss
                self.history.best_epoch = epoch
                self.save_checkpoint(self.checkpoint_dir / "best.pt", epoch)

            if (epoch + 1) % self.config.checkpoint_every_epochs == 0:
                self.save_checkpoint(self.checkpoint_dir / "last.pt", epoch)

            if self.early_stopping.step(val_loss):
                self.history.stopped_early = True
                break

        return self.history

    def save_checkpoint(self, path: Path, epoch: int) -> None:
        torch.save(
            {
                "epoch": epoch,
                "model_state": self.model.state_dict(),
                "optimizer_state": self.optimizer.state_dict(),
                "scheduler_state": self.scheduler.state_dict() if self.scheduler is not None else None,
                "best_val_loss": self.history.best_val_loss,
                "best_epoch": self.history.best_epoch,
            },
            path,
        )

    def load_checkpoint(self, path: Path) -> None:
        checkpoint = torch.load(path, map_location=self.device, weights_only=False)
        self.model.load_state_dict(checkpoint["model_state"])
        self.optimizer.load_state_dict(checkpoint["optimizer_state"])
        if self.scheduler is not None and checkpoint.get("scheduler_state") is not None:
            self.scheduler.load_state_dict(checkpoint["scheduler_state"])
        self.history.best_val_loss = checkpoint["best_val_loss"]
        self.history.best_epoch = checkpoint["best_epoch"]
        self.start_epoch = checkpoint["epoch"] + 1
