"""Shared data models for Experiment 5 (anchor stability vs supply voltage).

These are the types that flow from :mod:`experiment5.capture` (raw
firmware telemetry) through :mod:`experiment5.analyzer` (RF confidence
from ``experiment3``, PUF BER from ``experiment1``) to
:mod:`experiment5.statistics`/:mod:`experiment5.thresholds`
(:class:`VoltageSummary`, :class:`ThresholdSet`). Keeping them independent
of *how* a measurement was produced (real serial telemetry + real CNN
inference vs the hardware-free simulator) is what lets every stage
downstream stay unchanged across that migration.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any


def utc_timestamp() -> str:
    return datetime.now(UTC).isoformat()


@dataclass(slots=True)
class VoltageCaptureRecord:
    """One raw telemetry row exactly as the firmware reports it over serial
    (or as :class:`~experiment5.capture.SimulatedVoltageSource` fabricates it).

    Deliberately does **not** carry RF confidence, BER, or an auth mode --
    the firmware cannot compute any of those (no CNN, no host-stored PUF
    reference), so they are filled in afterward by
    :mod:`experiment5.analyzer` and :mod:`experiment5.thresholds`. See
    ``experiment5/README.md``'s "Serial protocol vs. enriched CSV" section.
    """

    voltage_label: str
    capture_index: int
    timestamp_ms: int
    voltage_v: float
    current_a: float
    power_w: float
    energy_j: float
    device_id: str
    source: str = "simulated"

    def to_dict(self) -> dict[str, Any]:
        return {
            "voltage_label": self.voltage_label,
            "capture_index": self.capture_index,
            "timestamp_ms": self.timestamp_ms,
            "voltage_v": self.voltage_v,
            "current_a": self.current_a,
            "power_w": self.power_w,
            "energy_j": self.energy_j,
            "device_id": self.device_id,
            "source": self.source,
        }


@dataclass(slots=True)
class RFMeasurement:
    """RF fingerprint confidence for one capture, from ``experiment3``'s
    real trained CNN (:func:`experiment3.confidence.rf_confidence`)."""

    predicted_node: str
    confidence: float
    class_probabilities: dict[str, float]


@dataclass(slots=True)
class PUFMeasurement:
    """SRAM-PUF BER + key-match result for one capture, from
    ``experiment1``'s real BER/reconstruction engines."""

    ber: float
    key_match: bool


@dataclass(slots=True)
class EnrichedRecord:
    """One fully-enriched row: firmware telemetry + RF confidence + PUF BER
    + the derived authentication mode -- the schema
    ``experiment5/results/measurements.csv`` is written in."""

    capture: VoltageCaptureRecord
    rf: RFMeasurement
    puf: PUFMeasurement
    auth_mode: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "voltage_label": self.capture.voltage_label,
            "capture_index": self.capture.capture_index,
            "timestamp_ms": self.capture.timestamp_ms,
            "voltage_v": self.capture.voltage_v,
            "current_a": self.capture.current_a,
            "power_w": self.capture.power_w,
            "energy_j": self.capture.energy_j,
            "device_id": self.capture.device_id,
            "rf_confidence": self.rf.confidence,
            "predicted_node": self.rf.predicted_node,
            "ber": self.puf.ber,
            "key_match": self.puf.key_match,
            "auth_mode": self.auth_mode,
            "source": self.capture.source,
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
class VoltageSummary:
    """One voltage level's full statistics -- one row in ``summary.csv``."""

    voltage_label: str
    nominal_voltage_v: float
    voltage_stats: DescriptiveStats
    """Descriptive stats of the *measured* voltage across captures (ripple = std)."""
    rf_stats: DescriptiveStats
    """Descriptive stats of RF confidence across captures at this voltage."""
    ber_stats: DescriptiveStats
    """Descriptive stats of PUF BER across captures at this voltage."""
    key_match_rate: float
    auth_mode: str
    """The dominant/derived authentication mode at this voltage (see
    :class:`experiment5.thresholds.VoltageDecisionEngine`)."""


@dataclass(slots=True)
class CorrelationResult:
    """Pearson correlation coefficients between voltage, RF confidence, and BER."""

    voltage_vs_rf: float
    voltage_vs_ber: float
    rf_vs_ber: float


@dataclass(slots=True)
class ThresholdSet:
    """Automatically-derived thresholds (:class:`experiment5.thresholds.ThresholdEngine`)."""

    method: str
    rf_threshold_full: float
    rf_threshold_normal: float
    ber_threshold_full: float
    ber_threshold_normal: float
    correction_margin: float
    """Headroom between the configured ECC's theoretical bit-error
    correction limit and ``ber_threshold_normal`` -- positive means the
    derived "normal" BER bar is safely inside what the code can still
    correct."""
    tau_bins: list[tuple[float, str]] = field(default_factory=list)
    """Voltage bin edges, each tagged with the authentication mode viable
    there -- ``[(voltage_v, mode), ...]``, sorted descending by voltage."""
