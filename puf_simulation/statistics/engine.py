"""Phase D10 -- the statistics engine.

Computes descriptive statistics (mean/median/variance/std/95% CI) over any
numeric series -- typically a column of a Monte Carlo results DataFrame
(:mod:`puf_simulation.experiments.monte_carlo`) or an enrollment result's
per-cell arrays -- and exports results to CSV, SQLite, and JSON.
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats as scipy_stats

from puf_simulation.core.math_utils import binary_entropy, wilson_score_interval


@dataclass(slots=True)
class DescriptiveStats:
    n: int
    mean: float
    median: float
    variance: float
    std: float
    ci_low: float
    ci_high: float


@dataclass(slots=True)
class ProportionStats:
    """Success/failure probability with a Wilson-score 95% CI, for boolean columns."""

    n: int
    successes: int
    probability: float
    ci_low: float
    ci_high: float


class StatisticsEngine:
    """Stateless computation helpers over pandas Series/DataFrames."""

    @staticmethod
    def describe(series: pd.Series, confidence: float = 0.95) -> DescriptiveStats:
        values = series.dropna().to_numpy(dtype=np.float64)
        n = values.size
        if n == 0:
            return DescriptiveStats(
                n=0,
                mean=float("nan"),
                median=float("nan"),
                variance=float("nan"),
                std=float("nan"),
                ci_low=float("nan"),
                ci_high=float("nan"),
            )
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
            variance=float(np.var(values, ddof=1)) if n > 1 else 0.0,
            std=std,
            ci_low=mean - margin,
            ci_high=mean + margin,
        )

    @staticmethod
    def success_probability(series: pd.Series) -> ProportionStats:
        values = series.dropna().astype(bool).to_numpy()
        n = values.size
        successes = int(values.sum())
        if n:
            low, high = wilson_score_interval(np.array([successes]), n)
        else:
            low, high = np.array([float("nan")]), np.array([float("nan")])
        return ProportionStats(
            n=n,
            successes=successes,
            probability=(successes / n) if n else float("nan"),
            ci_low=float(low[0]),
            ci_high=float(high[0]),
        )

    @staticmethod
    def entropy_estimate(p_one: np.ndarray) -> float:
        """Mean per-bit Shannon entropy (bits/bit) given each cell's P(bit=1)."""
        return float(np.mean(binary_entropy(p_one)))

    @staticmethod
    def summarize_by_group(df: pd.DataFrame, group_col: str, value_col: str) -> pd.DataFrame:
        """Per-group :class:`DescriptiveStats`, as a tidy DataFrame -- the
        typical shape consumed by BER/FER-vs-noise plots.
        """
        rows = []
        for key, group in df.groupby(group_col):
            stats = StatisticsEngine.describe(group[value_col])
            rows.append({group_col: key, **asdict(stats)})
        return pd.DataFrame(rows).sort_values(group_col).reset_index(drop=True)


def export_csv(df: pd.DataFrame, path: Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(path, index=False)
    return path


def export_json(df: pd.DataFrame, path: Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(json.loads(df.to_json(orient="records")), indent=2), encoding="utf-8")
    return path


def export_sqlite(df: pd.DataFrame, path: Path, table: str = "results") -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    # sqlite3.Connection's context manager only commits/rolls back the
    # transaction, it does NOT close the connection -- close explicitly to
    # avoid leaking a file handle per call.
    conn = sqlite3.connect(path)
    try:
        df.to_sql(table, conn, if_exists="replace", index=False)
        conn.commit()
    finally:
        conn.close()
    return path
