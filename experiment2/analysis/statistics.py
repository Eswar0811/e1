"""Extended per-field descriptive statistics over Experiment 2's real
per-primitive hardware captures.

Reuses :func:`experiment2.analyzer.describe` for mean/median/std/min/max/CI
(not reimplemented) and derives the additional fields the brief asks for
(variance, coefficient of variation, standard error) directly from those,
for each of latency (the ``duration`` column), voltage, current, power,
and energy.
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from pathlib import Path

import pandas as pd

from experiment2.analyzer import describe
from experiment2.models import DescriptiveStats

#: Public field name -> underlying capture DataFrame column (see
#: experiment2.raw_capture.load_raw_captures for the column set).
FIELD_COLUMNS: dict[str, str] = {
    "latency": "duration",
    "voltage": "voltage",
    "current": "current",
    "power": "power",
    "energy": "energy",
}


@dataclass(slots=True)
class FieldStatistics:
    """One (primitive, field) pair's full descriptive statistics."""

    field: str
    n: int
    mean: float
    median: float
    minimum: float
    maximum: float
    std: float
    variance: float
    coefficient_of_variation: float
    standard_error: float
    ci_low: float
    ci_high: float

    @classmethod
    def from_descriptive_stats(cls, field: str, stats: DescriptiveStats) -> FieldStatistics:
        variance = stats.std**2
        cv = (stats.std / stats.mean) if stats.mean else math.nan
        sem = (stats.std / math.sqrt(stats.n)) if stats.n > 0 else math.nan
        return cls(
            field=field,
            n=stats.n,
            mean=stats.mean,
            median=stats.median,
            minimum=stats.minimum,
            maximum=stats.maximum,
            std=stats.std,
            variance=variance,
            coefficient_of_variation=cv,
            standard_error=sem,
            ci_low=stats.ci_low,
            ci_high=stats.ci_high,
        )


@dataclass(slots=True)
class PrimitiveStatistics:
    """One primitive's full statistics across every field."""

    primitive: str
    n: int
    fields: dict[str, FieldStatistics]


def compute_field_statistics(series: pd.Series, field: str, confidence: float = 0.95) -> FieldStatistics:
    return FieldStatistics.from_descriptive_stats(field, describe(series, confidence))


def compute_primitive_statistics(df: pd.DataFrame, primitive: str, confidence: float = 0.95) -> PrimitiveStatistics:
    fields = {
        field: compute_field_statistics(df[column], field, confidence) for field, column in FIELD_COLUMNS.items()
    }
    return PrimitiveStatistics(primitive=primitive, n=len(df), fields=fields)


def compute_all_statistics(
    captures: dict[str, pd.DataFrame], confidence: float = 0.95
) -> list[PrimitiveStatistics]:
    """One :class:`PrimitiveStatistics` per primitive in ``captures``, in
    insertion order (idle, puf, ascon, ecdh by convention)."""
    return [compute_primitive_statistics(df, primitive, confidence) for primitive, df in captures.items()]


def to_wide_dataframe(stats: list[PrimitiveStatistics]) -> pd.DataFrame:
    """One row per primitive, one column per ``<field>_<stat>`` -- the shape
    ``primitive_statistics.csv`` is written in."""
    rows = []
    for primitive_stats in stats:
        row: dict[str, object] = {"primitive": primitive_stats.primitive, "n": primitive_stats.n}
        for field, field_stats in primitive_stats.fields.items():
            for key, value in asdict(field_stats).items():
                if key in ("field", "n"):
                    continue
                row[f"{field}_{key}"] = value
        rows.append(row)
    return pd.DataFrame(rows)


def write_primitive_statistics_csv(stats: list[PrimitiveStatistics], out_path: Path | str) -> Path:
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    to_wide_dataframe(stats).to_csv(out_path, index=False)
    return out_path
