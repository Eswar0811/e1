"""Numeric primitives shared by the reliability analyzer, statistics engine,
and Monte Carlo framework: binary entropy, Wilson score confidence
intervals, and Hamming distance/popcount over bit arrays.
"""

from __future__ import annotations

import numpy as np

_EPS = 1e-12


def binary_entropy(p: np.ndarray | float) -> np.ndarray:
    """Shannon entropy (bits) of a Bernoulli variable with P(1) = ``p``."""
    p_arr = np.clip(np.asarray(p, dtype=np.float64), _EPS, 1.0 - _EPS)
    return -(p_arr * np.log2(p_arr) + (1.0 - p_arr) * np.log2(1.0 - p_arr))


def wilson_score_interval(
    successes: np.ndarray, trials: int, z: float = 1.959963984540054
) -> tuple[np.ndarray, np.ndarray]:
    """95% (default ``z``) Wilson score confidence interval for a binomial proportion.

    Preferred over the naive normal-approximation interval because it stays
    inside ``[0, 1]`` and remains well-behaved for small ``trials`` or
    proportions near 0/1 -- both common with low enrollment boot counts.
    """
    n = float(trials)
    p_hat = np.asarray(successes, dtype=np.float64) / n
    denom = 1.0 + z * z / n
    center = p_hat + z * z / (2.0 * n)
    margin = z * np.sqrt((p_hat * (1.0 - p_hat) + z * z / (4.0 * n)) / n)
    low = (center - margin) / denom
    high = (center + margin) / denom
    return np.clip(low, 0.0, 1.0), np.clip(high, 0.0, 1.0)


def hamming_distance(a: np.ndarray, b: np.ndarray) -> int:
    """Number of differing bits between two equal-length 0/1 arrays."""
    if a.shape != b.shape:
        raise ValueError(f"shape mismatch: {a.shape} vs {b.shape}")
    return int(np.count_nonzero(a != b))


def popcount(bits: np.ndarray) -> int:
    """Number of set bits in a 0/1 array."""
    return int(np.count_nonzero(bits))


def bits_to_bytes(bits: np.ndarray) -> bytes:
    """Pack a 0/1 ``uint8`` array (MSB-first per byte) into raw bytes."""
    return np.packbits(bits.astype(np.uint8)).tobytes()


def bytes_to_bits(data: bytes, num_bits: int | None = None) -> np.ndarray:
    """Unpack raw bytes into a 0/1 ``uint8`` array, optionally truncated."""
    bits = np.unpackbits(np.frombuffer(data, dtype=np.uint8))
    return bits if num_bits is None else bits[:num_bits]
