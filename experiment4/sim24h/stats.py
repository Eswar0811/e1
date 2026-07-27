"""Statistical significance tests for the 24h simulation's packet log.

Thin wrapper around :func:`experiment4.analysis_full.run_statistical_tests`
(Shapiro-Wilk normality + Levene homogeneity-of-variance, then ANOVA or
Kruskal-Wallis as appropriate, per field) -- reused with a wider ``fields``
list rather than a third copy of that logic existing in the repo.
"""

from __future__ import annotations

import pandas as pd

from experiment4.analysis_full import FieldTestResult, render_statistical_tests_md, run_statistical_tests

SIM24H_STAT_FIELDS: tuple[str, ...] = (
    "Latency_ms",
    "Energy_uJ",
    "Power",
    "Voltage",
    "Current",
    "BatteryRemaining_pct",
    "HarvestedEnergy_uJ",
)


def run_energy_significance_tests(df: pd.DataFrame, alpha: float = 0.05) -> list[FieldTestResult]:
    """Cross-mode (FULL/NORMAL/LIGHT) hypothesis tests for every field the
    brief asks for (latency, energy, power, voltage, current, battery,
    harvested energy)."""
    return run_statistical_tests(df, alpha=alpha, fields=SIM24H_STAT_FIELDS)


def render_significance_report(results: list[FieldTestResult], alpha: float = 0.05) -> str:
    return render_statistical_tests_md(results, alpha=alpha)
