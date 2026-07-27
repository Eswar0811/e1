"""Experiment 5 -- descriptive statistics and cross-metric correlation.

Mirrors ``experiment1.metrics.describe`` / ``experiment2.analyzer.describe``
(mean/median/std/min/max + a Student-t 95% confidence interval); adds
Pearson correlation between voltage, RF confidence, and PUF BER (via
``scipy.stats.pearsonr`` -- never hand-rolled).
"""

from __future__ import annotations

import numpy as np
from scipy import stats as scipy_stats

from experiment5.models import CorrelationResult, DescriptiveStats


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


def pearson_correlation(x: np.ndarray | list[float], y: np.ndarray | list[float]) -> float:
    """Pearson correlation coefficient between two equal-length series.

    Returns ``nan`` for fewer than two points or a constant series (where
    correlation is undefined) instead of raising, since threshold/report
    code should degrade gracefully on small or degenerate voltage sweeps.
    """
    x_arr = np.asarray(x, dtype=np.float64)
    y_arr = np.asarray(y, dtype=np.float64)
    if x_arr.size < 2 or y_arr.size < 2 or np.std(x_arr) == 0 or np.std(y_arr) == 0:
        return float("nan")
    result = scipy_stats.pearsonr(x_arr, y_arr)
    return float(result.statistic)


def compute_correlations(voltages: list[float], confidences: list[float], bers: list[float]) -> CorrelationResult:
    """Pearson correlation between voltage, RF confidence, and PUF BER."""
    return CorrelationResult(
        voltage_vs_rf=pearson_correlation(voltages, confidences),
        voltage_vs_ber=pearson_correlation(voltages, bers),
        rf_vs_ber=pearson_correlation(confidences, bers),
    )
