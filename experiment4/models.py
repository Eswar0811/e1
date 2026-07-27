"""Shared data models for Experiment 4 (energy-adaptive authentication)."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from experiment4.protocol import AuthMode


def utc_timestamp() -> str:
    return datetime.now(UTC).isoformat()


@dataclass(slots=True)
class SenderTelemetry:
    """One INA219-shaped reading plus the mode it selects -- what the
    sender stores before building a packet (mirrors the brief's "Sender
    Firmware" section)."""

    voltage_v: float
    current_a: float
    power_w: float
    mode: AuthMode


@dataclass(slots=True)
class PacketOutcome:
    """One fully-processed packet: telemetry + transport + fog decision --
    the row shape ``experiment4_results.csv`` is written from."""

    timestamp: float
    node_id: int
    voltage_v: float
    current_a: float
    power_w: float
    mode: AuthMode
    latency_ms: float
    energy_uj: float
    success: bool
    rssi: float
    snr: float
    reason: str = ""

    def to_row(self) -> dict[str, Any]:
        return {
            "Timestamp": self.timestamp,
            "Node": self.node_id,
            "Voltage": round(self.voltage_v, 6),
            "Current": round(self.current_a, 6),
            "Power": round(self.power_w, 6),
            "Mode": self.mode.name,
            "Latency_ms": round(self.latency_ms, 6),
            "Energy_uJ": round(self.energy_uj, 6),
            "Success": int(self.success),
            "RSSI": round(self.rssi, 2),
            "SNR": round(self.snr, 2),
            "Reason": self.reason,
        }


RESULT_CSV_FIELDS = (
    "Timestamp",
    "Node",
    "Voltage",
    "Current",
    "Power",
    "Mode",
    "Latency_ms",
    "Energy_uJ",
    "Success",
    "RSSI",
    "SNR",
    "Reason",
)


@dataclass(slots=True)
class ModeSummary:
    """One authentication mode's aggregated statistics -- one row of
    ``experiment4_summary.csv``."""

    mode: str
    packet_count: int
    success_count: int
    success_rate: float
    packet_delivery_ratio: float
    avg_latency_ms: float
    avg_energy_uj: float
    avg_voltage_v: float
    avg_current_a: float
    avg_power_w: float
    false_acceptance_rate: float
    false_rejection_rate: float
    mode_share: float


@dataclass(slots=True)
class SessionKeyState:
    """Per-node negotiated key material for a FULL-mode ECDH session."""

    node_id: int
    session_key: bytes | None = None
    pending_local_pubkey: bytes | None = None
    established: bool = False


@dataclass(slots=True)
class ExperimentRunResult:
    outcomes: list[PacketOutcome] = field(default_factory=list)
    results_csv_path: str = ""
