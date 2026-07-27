"""Numeric primitives shared by the harvesting, storage, optimizer, and
analytics layers: unit conversions, safe clamping, and statistical helpers
(Wilson score confidence interval, running mean).
"""

from __future__ import annotations

import numpy as np


def clamp(value: float, low: float, high: float) -> float:
    """Clamp ``value`` into ``[low, high]``."""
    return max(low, min(high, value))


def mah_to_joules(capacity_mah: float, voltage_v: float) -> float:
    """Convert a battery capacity in mAh at a nominal voltage to joules.

    1 mAh = 3.6 coulomb; E = Q * V.
    """
    return capacity_mah * 3.6 * voltage_v


def capacitor_energy_j(capacitance_f: float, voltage_v: float) -> float:
    """Energy stored on an ideal capacitor: E = 1/2 C V^2."""
    return 0.5 * capacitance_f * voltage_v * voltage_v


def capacitor_voltage_v(capacitance_f: float, energy_j: float) -> float:
    """Inverse of :func:`capacitor_energy_j`: V = sqrt(2E / C)."""
    return float(np.sqrt(max(0.0, 2.0 * energy_j / capacitance_f)))


def wilson_score_interval(successes: int, trials: int, z: float = 1.959963984540054) -> tuple[float, float]:
    """95% (default ``z``) Wilson score confidence interval for a proportion.

    Stays inside ``[0, 1]`` and behaves well for small ``trials`` or
    proportions near 0/1 -- both common when counting authentication
    successes over a short deployment.
    """
    if trials <= 0:
        return float("nan"), float("nan")
    n = float(trials)
    p_hat = successes / n
    denom = 1.0 + z * z / n
    center = p_hat + z * z / (2.0 * n)
    margin = z * np.sqrt((p_hat * (1.0 - p_hat) + z * z / (4.0 * n)) / n)
    low = (center - margin) / denom
    high = (center + margin) / denom
    return float(clamp(low, 0.0, 1.0)), float(clamp(high, 0.0, 1.0))


def running_mean(values: np.ndarray) -> np.ndarray:
    """Cumulative running mean of a 1-D array (empty array -> empty array)."""
    values = np.asarray(values, dtype=np.float64)
    if values.size == 0:
        return values
    return np.cumsum(values) / np.arange(1, values.size + 1)
