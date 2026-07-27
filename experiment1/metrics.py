"""Experiment 1 -- BER / Hamming-distance metrics and the statistics engine.

``bit_error_rate``/``normalized_hamming_distance`` reuse
``puf_simulation.core.math_utils.hamming_distance`` rather than
reimplementing bit-array comparison; :func:`describe` mirrors
``puf_simulation.statistics.engine.StatisticsEngine.describe`` /
``experiment2.analyzer.describe`` (mean/median/std/min/max + a Student-t
95% confidence interval).
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from scipy import stats as scipy_stats

from experiment1.models import DescriptiveStats
from puf_simulation.core.math_utils import hamming_distance


def bit_error_rate(reference: np.ndarray, capture: np.ndarray) -> float:
    """Fraction of bits in ``capture`` that differ from ``reference``."""
    if reference.shape != capture.shape:
        raise ValueError(f"shape mismatch: {reference.shape} vs {capture.shape}")
    if reference.size == 0:
        return 0.0
    return hamming_distance(reference, capture) / reference.size


def normalized_hamming_distance(a: np.ndarray, b: np.ndarray) -> float:
    """Fraction of differing bits between two equal-length references.

    An ideal PUF gives ~0.5 (uncorrelated) between two *different*
    devices' references, and ~0.0 between repeated reads of the *same*
    device (modulo noise, which is what :func:`bit_error_rate` quantifies
    instead).
    """
    if a.shape != b.shape:
        raise ValueError(f"shape mismatch: {a.shape} vs {b.shape}")
    if a.size == 0:
        return 0.0
    return hamming_distance(a, b) / a.size


def describe(values: np.ndarray | list[float], confidence: float = 0.95) -> DescriptiveStats:
    """Mean/median/std/min/max + a two-sided Student-t confidence interval."""
    arr = np.asarray(values, dtype=np.float64)
    arr = arr[~np.isnan(arr)]
    n = arr.size
    if n == 0:
        nan = float("nan")
        return DescriptiveStats(n=0, mean=nan, median=nan, std=nan, minimum=nan, maximum=nan, ci_low=nan, ci_high=nan)
    mean = float(np.mean(arr))
    std = float(np.std(arr, ddof=1)) if n > 1 else 0.0
    if n > 1 and std > 0:
        sem = std / np.sqrt(n)
        margin = float(scipy_stats.t.ppf((1 + confidence) / 2, df=n - 1) * sem)
    else:
        margin = 0.0
    return DescriptiveStats(
        n=n,
        mean=mean,
        median=float(np.median(arr)),
        std=std,
        minimum=float(np.min(arr)),
        maximum=float(np.max(arr)),
        ci_low=mean - margin,
        ci_high=mean + margin,
    )


class MetricsEngine:
    """Stateless computation over reference bits / fresh captures across boards."""

    @staticmethod
    def intra_device_ber(reference_bits: np.ndarray, captures: list[np.ndarray]) -> list[float]:
        """One BER value per fresh capture, against the enrolled reference."""
        return [bit_error_rate(reference_bits, c) for c in captures]

    @staticmethod
    def inter_device_hd(references: dict[str, np.ndarray]) -> pd.DataFrame:
        """Pairwise normalized Hamming distance matrix across boards (0 on the diagonal)."""
        boards = list(references)
        matrix = np.zeros((len(boards), len(boards)), dtype=np.float64)
        for i, board_i in enumerate(boards):
            for j, board_j in enumerate(boards):
                if i == j:
                    continue
                matrix[i, j] = normalized_hamming_distance(references[board_i], references[board_j])
        return pd.DataFrame(matrix, index=boards, columns=boards)

    @staticmethod
    def stability(ber_values: list[float], confidence: float = 0.95) -> DescriptiveStats:
        """Mean/std/CI of intra-device BER -- the "stability" of a device's PUF response."""
        return describe(ber_values, confidence)
