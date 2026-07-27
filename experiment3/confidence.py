"""Phase G7 -- RF confidence score (C-phi).

C-phi is the softmax probability assigned to the predicted (or a specified
target) class, a value in [0, 1]. Example: predicted Node 2 with softmax
probability 0.986 -> C-phi = 0.986.
"""

from __future__ import annotations

import torch


def rf_confidence(probabilities: torch.Tensor, class_index: int | None = None) -> float:
    """Return C-phi for a single sample's probability vector.

    Args:
        probabilities: 1D tensor of per-class softmax probabilities, summing to 1.
        class_index: class to report confidence for; defaults to the argmax
            (the predicted class).
    """
    if probabilities.dim() != 1:
        raise ValueError(f"Expected a 1D probability vector, got shape {tuple(probabilities.shape)}")

    idx = class_index if class_index is not None else int(torch.argmax(probabilities).item())
    c_phi = float(probabilities[idx].item())
    return max(0.0, min(1.0, c_phi))


def batch_rf_confidence(probabilities: torch.Tensor) -> list[float]:
    """Return C-phi (confidence of the predicted class) for each row in a batch."""
    if probabilities.dim() != 2:
        raise ValueError(f"Expected a 2D batch of probability vectors, got shape {tuple(probabilities.shape)}")

    confidences, _ = probabilities.max(dim=1)
    return [max(0.0, min(1.0, float(c))) for c in confidences.tolist()]
