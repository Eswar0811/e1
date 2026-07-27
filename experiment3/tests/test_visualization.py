from __future__ import annotations

import numpy as np
import torch

from experiment3.cnn_model import RFFingerprintCNN
from experiment3.visualization import (
    plot_confusion_matrix,
    plot_roc_curves,
    plot_training_curves,
    plot_tsne_embeddings,
)


def test_plot_training_curves_writes_file(tmp_path):
    history = [
        {"epoch": 1, "train_loss": 1.0, "val_loss": 1.1, "train_accuracy": 0.4, "val_accuracy": 0.3},
        {"epoch": 2, "train_loss": 0.7, "val_loss": 0.8, "train_accuracy": 0.6, "val_accuracy": 0.5},
    ]
    out = plot_training_curves(history, tmp_path / "curves.png")
    assert out.exists()
    assert out.stat().st_size > 0


def test_plot_confusion_matrix_writes_file(tmp_path):
    cm = np.array([[3, 1, 0], [0, 4, 0], [1, 0, 5]])
    out = plot_confusion_matrix(cm, ["node1", "node2", "node3"], tmp_path / "cm.png")
    assert out.exists()


def test_plot_roc_curves_writes_file(tmp_path):
    roc = {
        "node1": {"fpr": [0, 0.2, 1], "tpr": [0, 0.8, 1], "auc": 0.9},
        "node2": {"fpr": [0, 0.1, 1], "tpr": [0, 0.9, 1], "auc": 0.95},
    }
    out = plot_roc_curves(roc, tmp_path / "roc.png")
    assert out.exists()


def test_plot_tsne_embeddings_writes_file(tmp_path):
    from PIL import Image

    from experiment3.dataset import RFSpectrogramDataset, Sample

    samples = []
    for cls in range(3):
        for i in range(6):
            img_path = tmp_path / f"img_{cls}_{i}.png"
            arr = (np.random.default_rng(cls * 10 + i).random((16, 16)) * 255).astype("uint8")
            Image.fromarray(arr, mode="L").save(img_path)
            samples.append(Sample(path=img_path, label=cls, class_name=f"node{cls+1}"))

    dataset = RFSpectrogramDataset(samples, image_size=16, grayscale=True)
    model = RFFingerprintCNN(num_classes=3, conv_channels=[4, 8])
    device = torch.device("cpu")

    out = plot_tsne_embeddings(
        model, dataset, device, tmp_path / "tsne.png", class_names=["node1", "node2", "node3"], perplexity=5
    )
    assert out.exists()
