from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from experiment1.metrics import MetricsEngine, bit_error_rate, describe, normalized_hamming_distance


def test_bit_error_rate_identical_is_zero() -> None:
    bits = np.array([0, 1, 1, 0, 1], dtype=np.uint8)
    assert bit_error_rate(bits, bits.copy()) == 0.0


def test_bit_error_rate_counts_differences() -> None:
    reference = np.array([0, 1, 1, 0, 1], dtype=np.uint8)
    capture = np.array([0, 0, 1, 1, 1], dtype=np.uint8)
    assert bit_error_rate(reference, capture) == pytest.approx(2 / 5)


def test_bit_error_rate_shape_mismatch_raises() -> None:
    with pytest.raises(ValueError, match="shape mismatch"):
        bit_error_rate(np.zeros(4, dtype=np.uint8), np.zeros(5, dtype=np.uint8))


def test_bit_error_rate_empty_is_zero() -> None:
    empty = np.array([], dtype=np.uint8)
    assert bit_error_rate(empty, empty) == 0.0


def test_normalized_hamming_distance_identical_is_zero() -> None:
    bits = np.array([1, 0, 1, 1], dtype=np.uint8)
    assert normalized_hamming_distance(bits, bits.copy()) == 0.0


def test_normalized_hamming_distance_fully_opposite_is_one() -> None:
    a = np.array([0, 0, 1, 1], dtype=np.uint8)
    b = np.array([1, 1, 0, 0], dtype=np.uint8)
    assert normalized_hamming_distance(a, b) == 1.0


def test_normalized_hamming_distance_shape_mismatch_raises() -> None:
    with pytest.raises(ValueError, match="shape mismatch"):
        normalized_hamming_distance(np.zeros(3, dtype=np.uint8), np.zeros(4, dtype=np.uint8))


def test_normalized_hamming_distance_empty_is_zero() -> None:
    empty = np.array([], dtype=np.uint8)
    assert normalized_hamming_distance(empty, empty) == 0.0


def test_describe_known_values() -> None:
    stats = describe([1.0, 2.0, 3.0, 4.0, 5.0])
    assert stats.n == 5
    assert stats.mean == pytest.approx(3.0)
    assert stats.median == pytest.approx(3.0)
    assert stats.minimum == pytest.approx(1.0)
    assert stats.maximum == pytest.approx(5.0)
    assert stats.ci_low < stats.mean < stats.ci_high


def test_describe_empty_is_nan() -> None:
    stats = describe([])
    assert stats.n == 0
    assert stats.mean != stats.mean  # NaN


def test_describe_single_value_zero_std() -> None:
    stats = describe([0.05])
    assert stats.n == 1
    assert stats.std == 0.0
    assert stats.ci_low == stats.ci_high == pytest.approx(0.05)


def test_metrics_engine_intra_device_ber() -> None:
    reference = np.array([0, 0, 0, 0], dtype=np.uint8)
    captures = [np.array([0, 0, 0, 0], dtype=np.uint8), np.array([1, 0, 0, 0], dtype=np.uint8)]
    values = MetricsEngine.intra_device_ber(reference, captures)
    assert values == pytest.approx([0.0, 0.25])


def test_metrics_engine_inter_device_hd_diagonal_zero() -> None:
    refs = {
        "a": np.array([0, 0, 1, 1], dtype=np.uint8),
        "b": np.array([1, 1, 0, 0], dtype=np.uint8),
        "c": np.array([0, 0, 1, 1], dtype=np.uint8),
    }
    hd = MetricsEngine.inter_device_hd(refs)
    assert isinstance(hd, pd.DataFrame)
    assert hd.loc["a", "a"] == 0.0
    assert hd.loc["a", "b"] == 1.0
    assert hd.loc["a", "c"] == 0.0


def test_metrics_engine_stability() -> None:
    stats = MetricsEngine.stability([0.05, 0.06, 0.04])
    assert stats.n == 3
    assert stats.mean == pytest.approx(0.05, abs=1e-9)
