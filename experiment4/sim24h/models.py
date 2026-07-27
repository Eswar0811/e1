"""Per-packet record for the 24h simulation's packet log.

Superset of :class:`experiment4.models.PacketOutcome`: keeps its field names
(``Timestamp, Node, Voltage, Current, Power, Mode, Latency_ms, Energy_uJ,
Success, RSSI, SNR, Reason``) unchanged so plotting/table functions written
against that shape (:mod:`experiment4.analysis_full`) work unmodified against
this log too, and adds the columns the brief's per-packet record needs that a
static per-mode-block run has no use for (time-of-day, attack label, battery
state).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(slots=True)
class Sim24hPacketRecord:
    """One simulated minute's packet: telemetry + transport + fog decision +
    battery/harvest state -- one row of ``packet_log.csv``."""

    packet_id: int
    timestamp: float
    hour: float
    node_id: int
    voltage_v: float
    current_a: float
    power_w: float
    mode: str
    latency_ms: float
    energy_uj: float
    success: bool
    rssi: float
    snr: float
    reason: str
    attack_type: str
    harvested_energy_uj: float
    battery_remaining_j: float
    battery_remaining_pct: float

    def to_row(self) -> dict[str, Any]:
        return {
            "PacketID": self.packet_id,
            "Timestamp": round(self.timestamp, 3),
            "Hour": round(self.hour, 6),
            "Node": self.node_id,
            "Voltage": round(self.voltage_v, 6),
            "Current": round(self.current_a, 6),
            "Power": round(self.power_w, 6),
            "Mode": self.mode,
            "Latency_ms": round(self.latency_ms, 6),
            "Energy_uJ": round(self.energy_uj, 6),
            "Success": int(self.success),
            "RSSI": round(self.rssi, 2),
            "SNR": round(self.snr, 2),
            "Reason": self.reason,
            "AttackType": self.attack_type,
            "HarvestedEnergy_uJ": round(self.harvested_energy_uj, 6),
            "BatteryRemaining_J": round(self.battery_remaining_j, 6),
            "BatteryRemaining_pct": round(self.battery_remaining_pct, 4),
        }


SIM24H_CSV_FIELDS: tuple[str, ...] = (
    "PacketID",
    "Timestamp",
    "Hour",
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
    "AttackType",
    "HarvestedEnergy_uJ",
    "BatteryRemaining_J",
    "BatteryRemaining_pct",
)
