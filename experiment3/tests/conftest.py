from __future__ import annotations

import numpy as np
import pytest
import yaml
from PIL import Image

CLASS_NAMES = ["node1", "node2", "node3"]
IMAGES_PER_CLASS = 8


def _make_image(path, seed: int, size: int = 64) -> None:
    rng = np.random.default_rng(seed)
    arr = rng.integers(0, 255, size=(size, size), dtype=np.uint8)
    Image.fromarray(arr, mode="L").convert("RGBA").save(path)


@pytest.fixture
def tiny_dataset_root(tmp_path):
    """Build a miniature dataset matching Phase F's node<N>_dataset/spectrograms/ layout."""
    root = tmp_path / "phase_f_output"
    for class_idx, class_name in enumerate(CLASS_NAMES):
        spec_dir = root / f"{class_name}_dataset" / "spectrograms"
        spec_dir.mkdir(parents=True)
        for i in range(IMAGES_PER_CLASS):
            _make_image(spec_dir / f"packet_{i:04d}.png", seed=class_idx * 100 + i)
    return root


@pytest.fixture
def tiny_train_config(tmp_path, tiny_dataset_root):
    config = {
        "dataset_root": str(tiny_dataset_root),
        "class_names": CLASS_NAMES,
        "num_classes": 3,
        "image_size": 32,
        "grayscale": True,
        "split": {"train": 0.6, "val": 0.2, "test": 0.2, "seed": 42},
        "batch_size": 4,
        "epochs": 2,
        "learning_rate": 0.001,
        "weight_decay": 0.0,
        "optimizer": "adam",
        "scheduler": {"name": "reduce_on_plateau", "mode": "min", "factor": 0.5, "patience": 5, "min_lr": 1e-6},
        "early_stopping": {"patience": 10, "min_delta": 0.0001, "metric": "val_loss"},
        "model": {"in_channels": 1, "conv_channels": [8, 16], "fc_hidden": 32, "dropout": 0.5},
        "checkpoint_path": str(tmp_path / "checkpoints"),
        "best_model_name": "best_model.pt",
        "last_model_name": "last_model.pt",
        "log_dir": str(tmp_path / "tensorboard"),
        "report_dir": str(tmp_path / "reports"),
        "num_workers": 0,
        "seed": 42,
        "device": "cpu",
    }
    config_path = tmp_path / "train.yaml"
    with open(config_path, "w") as f:
        yaml.safe_dump(config, f)
    return config_path
