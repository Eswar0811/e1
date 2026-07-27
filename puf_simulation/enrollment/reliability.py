"""Phase D3 -- per-cell reliability analysis.

Given a stack of boot observations for the same device, :class:`ReliabilityAnalyzer`
computes, for every cell: the majority-vote bit, flip probability, Shannon
entropy, a 95% Wilson confidence interval on P(bit=1), a composite
reliability score, and a :class:`ReliabilityClass` label.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from puf_simulation.config.schema import ReliabilityThresholds
from puf_simulation.core.math_utils import binary_entropy, wilson_score_interval
from puf_simulation.core.models import ReliabilityClass

_CLASS_ORDER = np.array(
    [
        ReliabilityClass.DISCARDED,
        ReliabilityClass.WEAK,
        ReliabilityClass.RELIABLE,
        ReliabilityClass.HIGHLY_RELIABLE,
    ],
    dtype=object,
)


@dataclass(slots=True)
class ReliabilityStats:
    """Per-cell statistics computed from a stack of boot observations."""

    majority_bit: np.ndarray
    confidence: np.ndarray
    flip_probability: np.ndarray
    entropy: np.ndarray
    ci_low: np.ndarray
    ci_high: np.ndarray
    reliability_score: np.ndarray
    reliability_class: np.ndarray


class ReliabilityAnalyzer:
    """Computes :class:`ReliabilityStats` from stacked boot observations."""

    def __init__(self, thresholds: ReliabilityThresholds) -> None:
        self.thresholds = thresholds

    def analyze(self, boots: np.ndarray) -> ReliabilityStats:
        """``boots`` has shape ``(boot_count, num_bits)`` of 0/1 ``uint8``."""
        if boots.ndim != 2:
            raise ValueError(f"expected a 2D (boot_count, num_bits) array, got shape {boots.shape}")
        boot_count = boots.shape[0]
        if boot_count < 2:
            raise ValueError("need at least 2 boot observations to analyze reliability")

        ones_count = boots.sum(axis=0, dtype=np.int64)
        p_one = ones_count / boot_count
        majority_bit = (p_one >= 0.5).astype(np.uint8)

        # confidence = fraction of observations agreeing with the majority bit
        confidence = np.where(majority_bit == 1, p_one, 1.0 - p_one)
        flip_probability = 1.0 - confidence
        entropy = binary_entropy(p_one)
        ci_low, ci_high = wilson_score_interval(ones_count, boot_count)

        # composite score in [0, 1]: rewards both high agreement and low entropy
        reliability_score = confidence * (1.0 - entropy)

        reliability_class = self._classify(reliability_score)

        return ReliabilityStats(
            majority_bit=majority_bit,
            confidence=confidence,
            flip_probability=flip_probability,
            entropy=entropy,
            ci_low=ci_low,
            ci_high=ci_high,
            reliability_score=reliability_score,
            reliability_class=reliability_class,
        )

    def _classify(self, reliability_score: np.ndarray) -> np.ndarray:
        """Five bands from four cut points: highly_reliable > reliable > weak > discard_below."""
        t = self.thresholds
        return np.select(
            condlist=[
                reliability_score >= t.highly_reliable,
                reliability_score >= t.reliable,
                reliability_score >= t.weak,
                reliability_score >= t.discard_below,
            ],
            choicelist=[
                ReliabilityClass.HIGHLY_RELIABLE,
                ReliabilityClass.RELIABLE,
                ReliabilityClass.WEAK,
                ReliabilityClass.UNSTABLE,
            ],
            default=ReliabilityClass.DISCARDED,
        )


def class_counts(reliability_class: np.ndarray) -> dict[str, int]:
    """Histogram of reliability-class labels, for reporting/CLI output."""
    values, counts = np.unique(reliability_class, return_counts=True)
    return {str(v): int(c) for v, c in zip(values, counts, strict=True)}
