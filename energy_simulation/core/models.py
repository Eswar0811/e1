"""Data models shared by every stage of the energy-simulation pipeline.

These are the types that flow from :mod:`energy_simulation.harvesting` through
:mod:`energy_simulation.storage`, :mod:`energy_simulation.node`,
:mod:`energy_simulation.authentication`, :mod:`energy_simulation.optimization`,
and out to :mod:`energy_simulation.analytics`. Keeping them independent of
*how* a value was produced (a synthetic model today, a measured INA219 trace
tomorrow) is what lets the rest of the pipeline stay unchanged across that
migration -- see the top-level ``energy_simulation/README.md``.

All energy is in joules (J), power in watts (W), time in seconds (s),
voltage in volts (V). State-of-charge (``soc``) is a dimensionless 0..1
fraction of usable energy capacity.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from energy_simulation.config.schema import AuthLevel


def utc_timestamp() -> str:
    return datetime.now(UTC).isoformat()


class NodeState(StrEnum):
    """Phase E4 node lifecycle states."""

    BOOT = "boot"
    INITIALIZE = "initialize"
    IDLE = "idle"
    HARVEST = "harvest"
    SENSE = "sense"
    AUTHENTICATE = "authenticate"
    TRANSMIT = "transmit"
    SLEEP = "sleep"
    WAKE = "wake"
    SHUTDOWN = "shutdown"


class PacketPriority(StrEnum):
    HIGH = "high"
    NORMAL = "normal"
    LOW = "low"


@dataclass(slots=True)
class HarvestSample:
    """One harvesting observation at simulated time ``t_s``."""

    t_s: float
    irradiance_w_m2: float
    power_w: float
    energy_j: float
    efficiency: float


@dataclass(slots=True)
class Packet:
    """A data packet awaiting authentication + transmission."""

    packet_id: int
    node_id: int
    priority: PacketPriority
    created_s: float
    auth_level: AuthLevel | None = None
    transmitted_s: float | None = None
    postpone_count: int = 0

    @property
    def delivered(self) -> bool:
        return self.transmitted_s is not None

    def latency_s(self) -> float | None:
        return None if self.transmitted_s is None else self.transmitted_s - self.created_s


@dataclass(slots=True)
class AuthDecision:
    """Output of the adaptive policy + optimizer for one scheduling opportunity."""

    transmit: bool
    auth_level: AuthLevel
    sleep_duration_s: float
    postpone: bool
    reason: str = ""


@dataclass(slots=True)
class StepRecord:
    """Per-timestep, per-node telemetry -- one row of the simulation trace.

    This is the single tabular type consumed by :mod:`energy_simulation.analytics`
    and :mod:`energy_simulation.visualization`; the same schema is produced
    whether the inputs are synthetic or measured, so the analytics/plotting
    pipeline never needs to change when hardware arrives.
    """

    t_s: float
    node_id: int
    state: NodeState
    irradiance_w_m2: float
    harvested_power_w: float
    harvested_energy_j: float
    consumed_energy_j: float
    stored_energy_j: float
    soc: float
    voltage_v: float
    auth_level: AuthLevel | None
    transmitted: bool
    auth_success: bool
    packets_queued: int
    lyapunov_queue: float
    lyapunov_drift: float

    def to_row(self) -> dict[str, Any]:
        return {
            "t_s": self.t_s,
            "node_id": self.node_id,
            "state": str(self.state),
            "irradiance_w_m2": self.irradiance_w_m2,
            "harvested_power_w": self.harvested_power_w,
            "harvested_energy_j": self.harvested_energy_j,
            "consumed_energy_j": self.consumed_energy_j,
            "stored_energy_j": self.stored_energy_j,
            "soc": self.soc,
            "voltage_v": self.voltage_v,
            "auth_level": None if self.auth_level is None else str(self.auth_level),
            "transmitted": self.transmitted,
            "auth_success": self.auth_success,
            "packets_queued": self.packets_queued,
            "lyapunov_queue": self.lyapunov_queue,
            "lyapunov_drift": self.lyapunov_drift,
        }


@dataclass(slots=True)
class NodeResult:
    """Full trace + terminal summary for one simulated node."""

    node_id: int
    records: list[StepRecord] = field(default_factory=list)
    delivered_packets: list[Packet] = field(default_factory=list)
    total_harvested_j: float = 0.0
    total_consumed_j: float = 0.0
    packets_created: int = 0
    packets_delivered: int = 0
    auth_attempts: int = 0
    auth_successes: int = 0
    recharge_cycles: int = 0
    lifetime_s: float | None = None
    brownouts: int = 0
