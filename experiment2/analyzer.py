"""Experiment 2 -- descriptive statistics over the per-primitive result CSVs.

Mirrors ``puf_simulation.statistics.engine.StatisticsEngine``: mean,
median, standard deviation, min, max, and a Student-t 95% confidence
interval over any numeric column of a results CSV, aggregated into the
``summary.csv`` table :mod:`experiment2.report` and :mod:`experiment2.plots`
both read.
"""

from __future__ import annotations

from dataclasses import asdict
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats as scipy_stats

from experiment2.config import Experiment2Config, resolve_path
from experiment2.models import DescriptiveStats, PrimitiveSummary


def describe(series: pd.Series, confidence: float = 0.95) -> DescriptiveStats:
    """Mean/median/std/min/max + a two-sided Student-t confidence interval."""
    values = series.dropna().to_numpy(dtype=np.float64)
    n = values.size
    if n == 0:
        nan = float("nan")
        return DescriptiveStats(n=0, mean=nan, median=nan, std=nan, minimum=nan, maximum=nan, ci_low=nan, ci_high=nan)
    mean = float(np.mean(values))
    std = float(np.std(values, ddof=1)) if n > 1 else 0.0
    if n > 1 and std > 0:
        sem = std / np.sqrt(n)
        margin = float(scipy_stats.t.ppf((1 + confidence) / 2, df=n - 1) * sem)
    else:
        margin = 0.0
    return DescriptiveStats(
        n=n,
        mean=mean,
        median=float(np.median(values)),
        std=std,
        minimum=float(np.min(values)),
        maximum=float(np.max(values)),
        ci_low=mean - margin,
        ci_high=mean + margin,
    )


class PrimitiveAnalyzer:
    """Loads one primitive's results CSV and computes its statistics."""

    def __init__(self, csv_path: Path | str) -> None:
        self.path = Path(csv_path)

    def dataframe(self) -> pd.DataFrame:
        if not self.path.exists() or self.path.stat().st_size == 0:
            return pd.DataFrame()
        return pd.read_csv(self.path)

    def summarize(self, primitive: str, confidence: float = 0.95) -> PrimitiveSummary:
        df = self.dataframe()
        if df.empty:
            empty = describe(pd.Series([], dtype=float), confidence)
            return PrimitiveSummary(primitive=primitive, n=0, energy_j=empty, duration_s=empty, power_w=empty)
        return PrimitiveSummary(
            primitive=primitive,
            n=len(df),
            energy_j=describe(df["energy"], confidence),
            duration_s=describe(df["duration"], confidence),
            power_w=describe(df["power"], confidence),
        )


def summarize_results_dir(config: Experiment2Config, primitives: list[str] | None = None) -> pd.DataFrame:
    """Build the ``summary.csv`` table: one row per primitive's descriptive stats."""
    results_dir = resolve_path(Path(config.output.results_dir))
    targets = primitives if primitives is not None else ["puf", "ascon", "ecdh"]
    rows = []
    for primitive in targets:
        summary = PrimitiveAnalyzer(results_dir / f"{primitive}.csv").summarize(primitive, config.confidence_level)
        row: dict[str, object] = {"primitive": primitive, "n": summary.n}
        row.update({f"energy_j_{k}": v for k, v in asdict(summary.energy_j).items() if k != "n"})
        row.update({f"duration_s_{k}": v for k, v in asdict(summary.duration_s).items() if k != "n"})
        row.update({f"power_w_{k}": v for k, v in asdict(summary.power_w).items() if k != "n"})
        rows.append(row)
    return pd.DataFrame(rows)


def write_summary_csv(config: Experiment2Config, primitives: list[str] | None = None) -> Path:
    """Compute and persist ``results/summary.csv``."""
    df = summarize_results_dir(config, primitives)
    out_path = resolve_path(Path(config.output.results_dir)) / "summary.csv"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(out_path, index=False)
    return out_path
