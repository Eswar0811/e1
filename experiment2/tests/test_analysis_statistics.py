from __future__ import annotations

import math

import pandas as pd
import pytest

from experiment2.analysis.statistics import (
    compute_all_statistics,
    compute_primitive_statistics,
    to_wide_dataframe,
)


def _synthetic_df(values: list[float]) -> pd.DataFrame:
    n = len(values)
    return pd.DataFrame(
        {
            "timestamp": range(n),
            "primitive": ["ascon"] * n,
            "iteration": range(n),
            "voltage": values,
            "current": values,
            "power": values,
            "energy": values,
            "duration": values,
        }
    )


def test_derived_fields_match_hand_computed_values():
    values = [1.0, 2.0, 3.0, 4.0, 5.0]
    df = _synthetic_df(values)
    stats = compute_primitive_statistics(df, "ascon")

    latency = stats.fields["latency"]
    assert latency.n == 5
    assert latency.mean == pytest.approx(3.0)
    assert latency.variance == pytest.approx(latency.std**2)
    assert latency.coefficient_of_variation == pytest.approx(latency.std / latency.mean)
    assert latency.standard_error == pytest.approx(latency.std / math.sqrt(5))


def test_zero_mean_gives_nan_coefficient_of_variation():
    df = _synthetic_df([-1.0, 0.0, 1.0])
    stats = compute_primitive_statistics(df, "ascon")
    assert math.isnan(stats.fields["voltage"].coefficient_of_variation)


def test_compute_all_statistics_and_wide_dataframe_shape():
    captures = {
        "idle": _synthetic_df([1.0, 1.1, 0.9]),
        "ascon": _synthetic_df([2.0, 2.1, 1.9]),
    }
    stats = compute_all_statistics(captures)
    assert [s.primitive for s in stats] == ["idle", "ascon"]

    wide = to_wide_dataframe(stats)
    assert len(wide) == 2
    assert "latency_mean" in wide.columns
    assert "energy_ci_high" in wide.columns
    assert "n" in wide.columns
