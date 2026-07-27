from __future__ import annotations

import numpy as np

from energy_simulation.core.math_utils import (
    capacitor_energy_j,
    capacitor_voltage_v,
    clamp,
    mah_to_joules,
    running_mean,
    wilson_score_interval,
)


def test_clamp():
    assert clamp(5, 0, 3) == 3
    assert clamp(-1, 0, 3) == 0
    assert clamp(2, 0, 3) == 2


def test_mah_to_joules():
    # 1000 mAh at 3.6 V = 1 Ah = 3600 C * 3.6 V = 12960 J
    assert abs(mah_to_joules(1000.0, 3.6) - 12960.0) < 1e-6


def test_capacitor_energy_voltage_roundtrip():
    e = capacitor_energy_j(2.0, 2.5)
    assert abs(capacitor_voltage_v(2.0, e) - 2.5) < 1e-9


def test_wilson_interval_bounds():
    low, high = wilson_score_interval(8, 10)
    assert 0.0 <= low <= 0.8 <= high <= 1.0
    assert wilson_score_interval(0, 0) == (float("nan"), float("nan")) or np.isnan(wilson_score_interval(0, 0)[0])


def test_running_mean():
    out = running_mean(np.array([1.0, 1.0, 1.0, 1.0]))
    assert np.allclose(out, 1.0)
    assert running_mean(np.array([])).size == 0
