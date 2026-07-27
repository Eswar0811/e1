from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from experiment2.analysis import stat_tests
from experiment2.raw_capture import load_raw_captures


def _synthetic_df(values: np.ndarray, primitive: str) -> pd.DataFrame:
    n = len(values)
    return pd.DataFrame(
        {
            "timestamp": range(n),
            "primitive": [primitive] * n,
            "iteration": range(n),
            "voltage": values,
            "current": values,
            "power": values,
            "energy": values,
            "duration": values,
        }
    )


def test_eta_squared_matches_hand_computation():
    group_a = np.array([1.0, 2.0, 3.0])
    group_b = np.array([10.0, 11.0, 12.0])
    eta = stat_tests._eta_squared([group_a, group_b])

    all_values = np.concatenate([group_a, group_b])
    grand_mean = all_values.mean()
    ss_between = 3 * (group_a.mean() - grand_mean) ** 2 + 3 * (group_b.mean() - grand_mean) ** 2
    ss_total = ((all_values - grand_mean) ** 2).sum()
    assert eta == pytest.approx(ss_between / ss_total)
    assert 0.0 <= eta <= 1.0


def test_epsilon_squared_is_dimensionless_and_finite_for_normal_groups():
    rng = np.random.default_rng(7)
    groups = [rng.normal(0, 1, 50), rng.normal(0, 1, 50), rng.normal(0, 1, 50)]
    h_stat = 4.2
    epsilon = stat_tests._epsilon_squared(h_stat, groups)
    assert np.isfinite(epsilon)


def test_wildly_different_groups_are_significant_with_large_effect():
    rng = np.random.default_rng(1)
    captures = {
        "idle": _synthetic_df(rng.normal(100.0, 5.0, 200), "idle"),
        "ecdh": _synthetic_df(rng.normal(223000.0, 500.0, 200), "ecdh"),
    }
    result = stat_tests.test_field(captures, "latency")
    assert result.significant
    assert result.effect_size > 0.5  # huge, obvious separation


def test_real_capture_latency_comparison_is_significant():
    captures = {
        "puf": load_raw_captures("experiment2/results", "puf"),
        "ecdh": load_raw_captures("experiment2/results", "ecdh"),
    }
    result = stat_tests.test_field(captures, "latency")
    assert result.method in ("anova", "kruskal-wallis")
    assert result.significant
    assert result.p_value < 0.05


def test_run_all_tests_covers_every_field():
    captures = {
        "idle": load_raw_captures("experiment2/results", "idle"),
        "ascon": load_raw_captures("experiment2/results", "ascon"),
    }
    results = stat_tests.run_all_tests(captures)
    assert {r.field for r in results} == {"latency", "voltage", "current", "power", "energy"}


def test_render_markdown_contains_all_fields():
    captures = {
        "idle": load_raw_captures("experiment2/results", "idle"),
        "ascon": load_raw_captures("experiment2/results", "ascon"),
    }
    results = stat_tests.run_all_tests(captures)
    md = stat_tests.render_markdown(results)
    assert "# Experiment 2 -- Statistical Significance Tests" in md
    for field in ("Latency", "Voltage", "Current", "Power", "Energy"):
        assert f"## {field}" in md
