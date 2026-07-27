"""Phase G8 -- visualization: loss/accuracy curves, confusion matrix, ROC, t-SNE."""

from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")  # headless-safe; callers may still show() their own figures interactively
import matplotlib.pyplot as plt
import numpy as np
import torch


def plot_training_curves(history: list[dict], out_path: str | Path) -> Path:
    """Plot train/val loss and accuracy curves side by side from a training history."""
    epochs = [h["epoch"] for h in history]

    fig, axes = plt.subplots(1, 2, figsize=(12, 5))

    axes[0].plot(epochs, [h["train_loss"] for h in history], label="train")
    axes[0].plot(epochs, [h["val_loss"] for h in history], label="val")
    axes[0].set_xlabel("Epoch")
    axes[0].set_ylabel("Loss")
    axes[0].set_title("Loss Curve")
    axes[0].legend()
    axes[0].grid(alpha=0.3)

    axes[1].plot(epochs, [h["train_accuracy"] for h in history], label="train")
    axes[1].plot(epochs, [h["val_accuracy"] for h in history], label="val")
    axes[1].set_xlabel("Epoch")
    axes[1].set_ylabel("Accuracy")
    axes[1].set_title("Accuracy Curve")
    axes[1].legend()
    axes[1].grid(alpha=0.3)

    fig.tight_layout()
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=150)
    plt.close(fig)
    return out_path


def plot_confusion_matrix(cm: np.ndarray, class_names: list[str], out_path: str | Path) -> Path:
    fig, ax = plt.subplots(figsize=(6, 5))
    im = ax.imshow(cm, cmap="Blues")
    ax.set_xticks(range(len(class_names)))
    ax.set_yticks(range(len(class_names)))
    ax.set_xticklabels(class_names, rotation=45, ha="right")
    ax.set_yticklabels(class_names)
    ax.set_xlabel("Predicted")
    ax.set_ylabel("True")
    ax.set_title("Confusion Matrix")

    thresh = cm.max() / 2.0 if cm.max() > 0 else 0.5
    for i in range(cm.shape[0]):
        for j in range(cm.shape[1]):
            ax.text(
                j, i, str(cm[i, j]),
                ha="center", va="center",
                color="white" if cm[i, j] > thresh else "black",
            )

    fig.colorbar(im, ax=ax)
    fig.tight_layout()
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=150)
    plt.close(fig)
    return out_path


def plot_roc_curves(roc: dict, out_path: str | Path) -> Path:
    fig, ax = plt.subplots(figsize=(6, 6))
    for class_name, curve in roc.items():
        auc = curve["auc"]
        label = f"{class_name} (AUC={auc:.3f})" if auc == auc else f"{class_name} (AUC=n/a)"
        ax.plot(curve["fpr"], curve["tpr"], label=label)

    ax.plot([0, 1], [0, 1], "k--", alpha=0.5, label="chance")
    ax.set_xlabel("False Positive Rate")
    ax.set_ylabel("True Positive Rate")
    ax.set_title("ROC Curves (one-vs-rest)")
    ax.legend(loc="lower right")
    ax.grid(alpha=0.3)

    fig.tight_layout()
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=150)
    plt.close(fig)
    return out_path


@torch.no_grad()
def plot_tsne_embeddings(
    model,
    dataset,
    device: torch.device,
    out_path: str | Path,
    class_names: list[str] | None = None,
    perplexity: float = 5.0,
    seed: int = 42,
) -> Path:
    """Run t-SNE on penultimate-layer CNN features and scatter-plot them by class."""
    from sklearn.manifold import TSNE
    from torch.utils.data import DataLoader

    model.eval()
    loader = DataLoader(dataset, batch_size=16, shuffle=False)

    features, labels = [], []
    for images, batch_labels in loader:
        images = images.to(device)
        emb = model.embed(images)
        features.append(emb.cpu().numpy())
        labels.extend(batch_labels.tolist())

    features = np.concatenate(features, axis=0)
    labels = np.array(labels)

    n_samples = features.shape[0]
    effective_perplexity = min(perplexity, max(1.0, (n_samples - 1) / 3))
    tsne = TSNE(n_components=2, perplexity=effective_perplexity, random_state=seed, init="pca")
    embedded = tsne.fit_transform(features)

    fig, ax = plt.subplots(figsize=(7, 6))
    unique_labels = sorted(set(labels.tolist()))
    for label in unique_labels:
        mask = labels == label
        name = class_names[label] if class_names else str(label)
        ax.scatter(embedded[mask, 0], embedded[mask, 1], label=name, alpha=0.8)

    ax.set_title("t-SNE of CNN Feature Embeddings")
    ax.set_xlabel("Component 1")
    ax.set_ylabel("Component 2")
    ax.legend()
    ax.grid(alpha=0.3)

    fig.tight_layout()
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=150)
    plt.close(fig)
    return out_path
