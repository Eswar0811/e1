from __future__ import annotations

from pathlib import Path

import torch
from torch.utils.data import DataLoader, TensorDataset

from rf_pipeline.config.schema import EarlyStoppingConfig
from rf_pipeline.models.factory import create_model
from rf_pipeline.training.callbacks import EarlyStopping
from rf_pipeline.training.seed import set_seed
from rf_pipeline.training.trainer import Trainer


def _toy_loaders(num_classes: int, batch_size: int = 4):
    x = torch.randn(16, 1, 8, 8)
    y = torch.randint(0, num_classes, (16,))
    loader = DataLoader(TensorDataset(x, y), batch_size=batch_size)
    return loader, loader


def test_set_seed_is_reproducible():
    set_seed(123)
    a = torch.rand(5)
    set_seed(123)
    b = torch.rand(5)
    assert torch.equal(a, b)


def test_early_stopping_triggers_after_patience():
    stopper = EarlyStopping(EarlyStoppingConfig(enabled=True, patience=2, min_delta=0.0))
    assert stopper.step(1.0) is False
    assert stopper.step(1.0) is False  # 1st bad epoch (no improvement)
    assert stopper.step(1.0) is True  # 2nd bad epoch -> patience exhausted


def test_early_stopping_resets_on_improvement():
    stopper = EarlyStopping(EarlyStoppingConfig(enabled=True, patience=2, min_delta=0.0))
    stopper.step(1.0)
    stopper.step(0.5)  # improvement resets the bad-epoch counter
    assert stopper.num_bad_epochs == 0


def test_early_stopping_disabled_never_stops():
    stopper = EarlyStopping(EarlyStoppingConfig(enabled=False, patience=1))
    assert stopper.step(1.0) is False
    assert stopper.step(1.0) is False


def test_trainer_fit_produces_history_and_checkpoints(model_config, training_config, tmp_path: Path):
    model = create_model(model_config)
    train_loader, val_loader = _toy_loaders(model_config.num_classes)
    trainer = Trainer(model, training_config, checkpoint_dir=tmp_path)
    history = trainer.fit(train_loader, val_loader)

    assert len(history.epochs) == training_config.epochs
    assert (tmp_path / "best.pt").exists()
    assert (tmp_path / "last.pt").exists()


def test_trainer_resume_continues_from_saved_epoch(model_config, training_config, tmp_path: Path):
    model = create_model(model_config)
    train_loader, val_loader = _toy_loaders(model_config.num_classes)
    trainer = Trainer(model, training_config, checkpoint_dir=tmp_path)
    trainer.fit(train_loader, val_loader)

    resumed_model = create_model(model_config)
    resumed_trainer = Trainer(resumed_model, training_config, checkpoint_dir=tmp_path)
    resumed_trainer.load_checkpoint(tmp_path / "last.pt")
    assert resumed_trainer.start_epoch == training_config.epochs
