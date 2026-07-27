from __future__ import annotations

import pytest

from experiment5.statistics import compute_correlations, describe, pearson_correlation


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
    stats = describe([0.5])
    assert stats.n == 1
    assert stats.std == 0.0
    assert stats.ci_low == stats.ci_high == pytest.approx(0.5)


def test_pearson_correlation_perfect_positive() -> None:
    assert pearson_correlation([1, 2, 3, 4], [1, 2, 3, 4]) == pytest.approx(1.0)


def test_pearson_correlation_perfect_negative() -> None:
    assert pearson_correlation([1, 2, 3, 4], [4, 3, 2, 1]) == pytest.approx(-1.0)


def test_pearson_correlation_too_few_points_is_nan() -> None:
    assert pearson_correlation([1.0], [2.0]) != pearson_correlation([1.0], [2.0])  # nan != nan


def test_pearson_correlation_constant_series_is_nan() -> None:
    result = pearson_correlation([1.0, 1.0, 1.0], [1.0, 2.0, 3.0])
    assert result != result  # nan


def test_compute_correlations_returns_all_three() -> None:
    result = compute_correlations([5.0, 4.5, 4.0], [0.99, 0.9, 0.8], [0.01, 0.03, 0.05])
    assert result.voltage_vs_rf == pytest.approx(pearson_correlation([5.0, 4.5, 4.0], [0.99, 0.9, 0.8]))
    assert result.voltage_vs_ber == pytest.approx(pearson_correlation([5.0, 4.5, 4.0], [0.01, 0.03, 0.05]))
    assert result.rf_vs_ber == pytest.approx(pearson_correlation([0.99, 0.9, 0.8], [0.01, 0.03, 0.05]))
