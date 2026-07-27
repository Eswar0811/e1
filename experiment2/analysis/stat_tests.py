"""Cross-primitive significance testing over Experiment 2's real captures.

For each field (latency/voltage/current/power/energy), tests whether the
four primitives' distributions differ: checks ANOVA's assumptions
(per-group normality via Shapiro-Wilk, homogeneity of variance via
Levene's test) and uses one-way ANOVA (``scipy.stats.f_oneway``) only when
both hold; otherwise falls back to the non-parametric Kruskal-Wallis H-test
(``scipy.stats.kruskal``), which assumes neither. Reports an effect size
either way (eta-squared for ANOVA, epsilon-squared for Kruskal-Wallis) so
statistical significance and practical magnitude are both visible.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats as scipy_stats

from experiment2.analysis.statistics import FIELD_COLUMNS

_ALPHA = 0.05
_SHAPIRO_MAX_N = 5000  # Shapiro-Wilk's own recommended practical sample-size ceiling


@dataclass(slots=True)
class GroupNormality:
    primitive: str
    n: int
    shapiro_p: float | None
    normal: bool


@dataclass(slots=True)
class FieldTestResult:
    field: str
    groups: list[GroupNormality]
    levene_p: float
    variances_equal: bool
    method: str  # "anova" | "kruskal-wallis"
    statistic: float
    p_value: float
    effect_size_name: str  # "eta_squared" | "epsilon_squared"
    effect_size: float
    significant: bool


def _shapiro_p(values: np.ndarray) -> float | None:
    """Shapiro-Wilk p-value, or ``None`` if the sample can't be tested
    (too few points, or too many for the test's own recommended ceiling)."""
    n = values.size
    if n < 3:
        return None
    sample = values if n <= _SHAPIRO_MAX_N else np.random.default_rng(42).choice(values, size=_SHAPIRO_MAX_N, replace=False)
    try:
        return float(scipy_stats.shapiro(sample).pvalue)
    except ValueError:
        return None


def _eta_squared(groups: list[np.ndarray]) -> float:
    all_values = np.concatenate(groups)
    grand_mean = all_values.mean()
    ss_between = sum(g.size * (g.mean() - grand_mean) ** 2 for g in groups)
    ss_total = ((all_values - grand_mean) ** 2).sum()
    return float(ss_between / ss_total) if ss_total > 0 else math.nan


def _epsilon_squared(h_statistic: float, groups: list[np.ndarray]) -> float:
    n = sum(g.size for g in groups)
    k = len(groups)
    if n - k <= 0:
        return math.nan
    return float((h_statistic - k + 1) / (n - k))


def test_field(captures: dict[str, pd.DataFrame], field: str, alpha: float = _ALPHA) -> FieldTestResult:
    column = FIELD_COLUMNS[field]
    primitives = list(captures.keys())
    groups = [captures[p][column].dropna().to_numpy(dtype=np.float64) for p in primitives]

    group_normality = []
    all_normal = True
    for primitive, values in zip(primitives, groups, strict=True):
        p_value = _shapiro_p(values)
        normal = p_value is not None and p_value > alpha
        all_normal = all_normal and normal
        group_normality.append(GroupNormality(primitive=primitive, n=values.size, shapiro_p=p_value, normal=normal))

    levene_p = float(scipy_stats.levene(*groups).pvalue) if all(g.size >= 2 for g in groups) else math.nan
    variances_equal = not math.isnan(levene_p) and levene_p > alpha

    if all_normal and variances_equal:
        result = scipy_stats.f_oneway(*groups)
        method = "anova"
        effect_name = "eta_squared"
        effect = _eta_squared(groups)
    else:
        result = scipy_stats.kruskal(*groups)
        method = "kruskal-wallis"
        effect_name = "epsilon_squared"
        effect = _epsilon_squared(float(result.statistic), groups)

    return FieldTestResult(
        field=field,
        groups=group_normality,
        levene_p=levene_p,
        variances_equal=variances_equal,
        method=method,
        statistic=float(result.statistic),
        p_value=float(result.pvalue),
        effect_size_name=effect_name,
        effect_size=effect,
        significant=float(result.pvalue) < alpha,
    )


def run_all_tests(captures: dict[str, pd.DataFrame], alpha: float = _ALPHA) -> list[FieldTestResult]:
    return [test_field(captures, field, alpha) for field in FIELD_COLUMNS]


def _effect_size_label(name: str, value: float) -> str:
    """Cohen-style qualitative bands for eta-squared/epsilon-squared (same
    0.01/0.06/0.14 thresholds Cohen defined for eta-squared, conventionally
    reused for epsilon-squared since both are proportion-of-variance measures)."""
    if math.isnan(value):
        return "n/a"
    if value < 0.01:
        return "negligible"
    if value < 0.06:
        return "small"
    if value < 0.14:
        return "medium"
    return "large"


def render_markdown(results: list[FieldTestResult], alpha: float = _ALPHA) -> str:
    lines = [
        "# Experiment 2 -- Statistical Significance Tests",
        "",
        f"Cross-primitive comparison (idle vs. PUF vs. ASCON vs. ECDH) at alpha={alpha}. "
        "Per field: Shapiro-Wilk tests each primitive's distribution for normality, "
        "Levene's test checks homogeneity of variance across primitives; one-way ANOVA "
        "is used only when both hold, otherwise the non-parametric Kruskal-Wallis H-test.",
        "",
    ]
    for result in results:
        lines.append(f"## {result.field.capitalize()}")
        lines.append("")
        lines.append("| Primitive | n | Shapiro-Wilk p | Normal? |")
        lines.append("|---|---|---|---|")
        for group in result.groups:
            p_str = f"{group.shapiro_p:.4g}" if group.shapiro_p is not None else "n/a"
            lines.append(f"| {group.primitive} | {group.n} | {p_str} | {'yes' if group.normal else 'no'} |")
        lines.append("")
        lines.append(f"- Levene's test (homogeneity of variance): p={result.levene_p:.4g} "
                     f"({'equal' if result.variances_equal else 'unequal'} variances)")
        lines.append(f"- Method used: **{result.method}**")
        lines.append(f"- Statistic: {result.statistic:.6g}, p-value: {result.p_value:.6g} "
                     f"({'significant' if result.significant else 'not significant'} at alpha={alpha})")
        lines.append(
            f"- Effect size ({result.effect_size_name}): {result.effect_size:.4g} "
            f"({_effect_size_label(result.effect_size_name, result.effect_size)})"
        )
        lines.append("")
    return "\n".join(lines)


def write_statistical_tests_md(results: list[FieldTestResult], out_path: Path | str, alpha: float = _ALPHA) -> Path:
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(render_markdown(results, alpha), encoding="utf-8")
    return out_path
