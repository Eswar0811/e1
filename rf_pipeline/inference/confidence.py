"""Confidence estimation from model logits (Phase F7)."""

from __future__ import annotations

import numpy as np
import torch


def softmax_probabilities(logits: torch.Tensor, temperature: float = 1.0) -> np.ndarray:
    """``(batch, num_classes)`` logits -> ``(batch, num_classes)`` softmax probabilities."""
    scaled = logits / temperature
    probs = torch.softmax(scaled, dim=-1)
    return probs.detach().cpu().numpy()


def top_k(probabilities: dict[str, float], k: int) -> list[tuple[str, float]]:
    """The ``k`` highest-probability ``(label, probability)`` pairs, descending."""
    return sorted(probabilities.items(), key=lambda item: item[1], reverse=True)[:k]
