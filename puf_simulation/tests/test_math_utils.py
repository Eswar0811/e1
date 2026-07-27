from __future__ import annotations

import numpy as np

from puf_simulation.core.math_utils import (
    binary_entropy,
    bits_to_bytes,
    bytes_to_bits,
    hamming_distance,
    popcount,
    wilson_score_interval,
)


def test_binary_entropy_extremes_and_max():
    assert binary_entropy(0.5) == 1.0
    assert binary_entropy(0.0) < 0.01
    assert binary_entropy(1.0) < 0.01


def test_wilson_interval_contains_point_estimate():
    low, high = wilson_score_interval(np.array([18]), 20)
    assert 0.0 <= low[0] <= 0.9 <= high[0] <= 1.0


def test_wilson_interval_narrows_with_more_trials():
    low_small, high_small = wilson_score_interval(np.array([50]), 100)
    low_big, high_big = wilson_score_interval(np.array([500]), 1000)
    assert (high_big[0] - low_big[0]) < (high_small[0] - low_small[0])


def test_hamming_distance_and_popcount():
    a = np.array([1, 0, 1, 1], dtype=np.uint8)
    b = np.array([1, 1, 1, 0], dtype=np.uint8)
    assert hamming_distance(a, b) == 2
    assert popcount(a) == 3


def test_bits_bytes_roundtrip():
    rng = np.random.default_rng(0)
    bits = rng.integers(0, 2, 37, dtype=np.uint8)
    packed = bits_to_bytes(bits)
    restored = bytes_to_bits(packed, num_bits=37)
    assert (restored == bits).all()
