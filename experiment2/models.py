"""Shared data models for Experiment 2 (per-primitive energy benchmarking).

These are the types that flow from :mod:`experiment2.logger` (raw
voltage/current samples) through :mod:`experiment2.benchmarks` (one
:class:`IterationRecord` per measured repetition) to
:mod:`experiment2.analyzer` (:class:`DescriptiveStats` /
:class:`PrimitiveSummary`). Keeping them independent of *how* a sample was
produced (simulated today, real INA219 serial data later) is what lets
:mod:`experiment2.analyzer`, :mod:`experiment2.report`, and
:mod:`experiment2.plots` stay unchanged across that migration.
"""

from __future__ import annotations

from dataclasses import dataclass

#: CSV column order for the per-iteration results files (``results/*.csv``).
FIELDS: tuple[str, ...] = (
    "timestamp",
    "primitive",
    "iteration",
    "voltage",
    "current",
    "power",
    "energy",
    "duration",
)


@dataclass(slots=True)
class EnergySample:
    """One INA219-shaped instantaneous observation: voltage, current, power.

    ``power_w`` is derived from ``voltage_v * current_a`` when not supplied
    explicitly, matching how a real INA219 reports bus voltage and shunt
    current as the primary registers with power computed downstream.
    """

    timestamp: float
    voltage_v: float
    current_a: float
    power_w: float = 0.0

    def __post_init__(self) -> None:
        if self.power_w == 0.0:
            self.power_w = self.voltage_v * self.current_a


@dataclass(slots=True)
class IterationRecord:
    """One CSV row: a single benchmark iteration's timing + energy result."""

    timestamp: float
    primitive: str
    iteration: int
    voltage_v: float
    current_a: float
    power_w: float
    energy_j: float
    duration_s: float

    def to_row(self) -> dict[str, object]:
        return {
            "timestamp": self.timestamp,
            "primitive": self.primitive,
            "iteration": self.iteration,
            "voltage": self.voltage_v,
            "current": self.current_a,
            "power": self.power_w,
            "energy": self.energy_j,
            "duration": self.duration_s,
        }


@dataclass(slots=True)
class DescriptiveStats:
    """Mean/median/std/min/max + a confidence interval over one numeric column."""

    n: int
    mean: float
    median: float
    std: float
    minimum: float
    maximum: float
    ci_low: float
    ci_high: float


@dataclass(slots=True)
class PrimitiveSummary:
    """One primitive's full statistics, as written to a ``summary.csv`` row."""

    primitive: str
    n: int
    energy_j: DescriptiveStats
    duration_s: DescriptiveStats
    power_w: DescriptiveStats
