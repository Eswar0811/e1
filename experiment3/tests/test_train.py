from __future__ import annotations

import json
import math
from pathlib import Path

import torch

from experiment3.cnn_model import build_model
from experiment3.dataset import load_config
from experiment3.train import EarlyStopping, build_optimizer, build_scheduler, get_device, train


def test_get_device_defaults_to_cpu_when_requested():
    assert get_device("cpu") == torch.device("cpu")


def test_build_optimizer_and_scheduler_from_config():
    model = build_model({"num_classes": 3, "model": {}})
    config = {
        "optimizer": "adam",
        "learning_rate": 0.01,
        "weight_decay": 0.0,
        "scheduler": {"name": "reduce_on_plateau", "mode": "min", "factor": 0.5, "patience": 2, "min_lr": 1e-6},
    }
    optimizer = build_optimizer(model, config)
    scheduler = build_scheduler(optimizer, config)
    assert isinstance(optimizer, torch.optim.Adam)
    assert isinstance(scheduler, torch.optim.lr_scheduler.ReduceLROnPlateau)


def test_early_stopping_tracks_best_and_triggers():
    es = EarlyStopping(patience=2, min_delta=0.0, mode="min")
    assert es.step(1.0) is True   # first value is always "best"
    assert es.step(1.0) is False  # no improvement
    assert es.should_stop is False
    assert es.step(1.0) is False  # patience exhausted
    assert es.should_stop is True


def test_early_stopping_max_mode_for_accuracy():
    es = EarlyStopping(patience=1, min_delta=0.0, mode="max")
    assert es.step(0.5) is True
    assert es.step(0.6) is True
    assert es.step(0.6) is False
    assert es.should_stop is True


def test_train_runs_end_to_end_and_saves_checkpoints(tiny_train_config):
    result = train(tiny_train_config)

    config = load_config(tiny_train_config)
    checkpoint_dir = Path(config["checkpoint_path"])
    best_path = checkpoint_dir / config["best_model_name"]
    last_path = checkpoint_dir / config["last_model_name"]
    history_path = checkpoint_dir / "history.json"

    assert best_path.exists()
    assert last_path.exists()
    assert history_path.exists()

    with open(history_path) as f:
        history = json.load(f)
    assert len(history) == config["epochs"]
    for record in history:
        assert math.isfinite(record["train_loss"])
        assert math.isfinite(record["val_loss"])

    checkpoint = torch.load(best_path, map_location="cpu", weights_only=False)
    assert "model_state_dict" in checkpoint
    assert checkpoint["class_to_idx"] == {"node1": 0, "node2": 1, "node3": 2}

    assert Path(result["best_checkpoint"]) == best_path
