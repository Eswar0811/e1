from __future__ import annotations

from pathlib import Path

from experiment3.dataset import load_config
from experiment3.train import train


def _first_test_image(dataset_root: Path) -> Path:
    spec_dir = dataset_root / "node1_dataset" / "spectrograms"
    return sorted(spec_dir.glob("*.png"))[0]


def test_predict_returns_valid_result(tiny_train_config, tiny_dataset_root):
    train(tiny_train_config)
    config = load_config(tiny_train_config)
    checkpoint = Path(config["checkpoint_path"]) / config["best_model_name"]

    from experiment3.infer import predict

    image_path = _first_test_image(tiny_dataset_root)
    result = predict(image_path, checkpoint)

    assert result["predicted_node"] in {"node1", "node2", "node3"}
    assert 0.0 <= result["confidence"] <= 1.0
    assert set(result["class_probabilities"]) == {"node1", "node2", "node3"}
    total_prob = sum(result["class_probabilities"].values())
    assert abs(total_prob - 1.0) < 1e-4
    assert result["class_probabilities"][result["predicted_node"]] == max(result["class_probabilities"].values())


def test_predict_reuses_preloaded_model(tiny_train_config, tiny_dataset_root):
    train(tiny_train_config)
    config = load_config(tiny_train_config)
    checkpoint = Path(config["checkpoint_path"]) / config["best_model_name"]

    from experiment3.infer import load_checkpoint, predict

    model, idx_to_class, cfg, device = load_checkpoint(checkpoint)
    image_path = _first_test_image(tiny_dataset_root)

    result = predict(image_path, model=model, idx_to_class=idx_to_class, config=cfg, device=device)
    assert result["predicted_node"] in idx_to_class.values()
