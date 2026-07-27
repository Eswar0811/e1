"""Phase E3 -- node energy-consumption model.

Translates node activity into joules using the per-operation costs from
``simulation.yaml``. Two cost kinds are supported:

* *power-based* states (MCU active/sleep, idle) cost ``power_w * dt``;
* *event-based* operations (LoRa TX/RX, SRAM-PUF, ASCON auth, sensor sample)
  cost a fixed energy per occurrence.

:class:`ConsumptionModel` is stateless; :class:`EnergyLedger` accumulates the
running per-category totals used for the energy-accounting analytics (E9).
Every number here is directly replaceable by a measured INA219 figure.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from energy_simulation.config.schema import AuthLevelSpec, OperationCostsConfig
from energy_simulation.core.models import NodeState


@dataclass(slots=True)
class EnergyLedger:
    """Cumulative energy accounting, per activity category (J)."""

    mcu_active: float = 0.0
    mcu_sleep: float = 0.0
    idle: float = 0.0
    lora_tx: float = 0.0
    lora_rx: float = 0.0
    sram_puf: float = 0.0
    ascon_auth: float = 0.0
    sensor: float = 0.0
    boot: float = 0.0

    def total(self) -> float:
        return (
            self.mcu_active
            + self.mcu_sleep
            + self.idle
            + self.lora_tx
            + self.lora_rx
            + self.sram_puf
            + self.ascon_auth
            + self.sensor
            + self.boot
        )

    def as_dict(self) -> dict[str, float]:
        return {
            "mcu_active": self.mcu_active,
            "mcu_sleep": self.mcu_sleep,
            "idle": self.idle,
            "lora_tx": self.lora_tx,
            "lora_rx": self.lora_rx,
            "sram_puf": self.sram_puf,
            "ascon_auth": self.ascon_auth,
            "sensor": self.sensor,
            "boot": self.boot,
            "total": self.total(),
        }


@dataclass(slots=True)
class ConsumptionModel:
    """Stateless per-operation energy cost calculator."""

    config: OperationCostsConfig
    ledger: EnergyLedger = field(default_factory=EnergyLedger)

    # -- power-based state dwell costs -------------------------------------
    def state_dwell_j(self, state: NodeState, dt_s: float) -> float:
        """Energy to remain in a power-defined state for ``dt_s`` seconds."""
        if state is NodeState.SLEEP:
            cost = self.config.mcu_sleep_w * dt_s
            self.ledger.mcu_sleep += cost
        elif state in (NodeState.IDLE, NodeState.HARVEST, NodeState.WAKE):
            cost = self.config.idle_w * dt_s
            self.ledger.idle += cost
        else:  # BOOT/INITIALIZE/SENSE/AUTHENTICATE/TRANSMIT are MCU-active
            cost = self.config.mcu_active_w * dt_s
            self.ledger.mcu_active += cost
        return cost

    # -- event-based operation costs ---------------------------------------
    def sense_j(self) -> float:
        cost = self.config.sensor_sample_j + self.config.mcu_active_w * self.config.sense_duration_s
        self.ledger.sensor += self.config.sensor_sample_j
        self.ledger.mcu_active += self.config.mcu_active_w * self.config.sense_duration_s
        return cost

    def authenticate_j(self, level: AuthLevelSpec) -> float:
        """ASCON authentication at a given tier, optionally preceded by a
        SRAM-PUF key reconstruction."""
        cost = level.energy_j
        self.ledger.ascon_auth += level.energy_j
        if self.config.authenticate_includes_puf:
            cost += self.config.sram_puf_j
            self.ledger.sram_puf += self.config.sram_puf_j
        return cost

    def transmit_j(self) -> float:
        self.ledger.lora_tx += self.config.lora_tx_j
        return self.config.lora_tx_j

    def receive_j(self) -> float:
        self.ledger.lora_rx += self.config.lora_rx_j
        return self.config.lora_rx_j

    def puf_j(self) -> float:
        self.ledger.sram_puf += self.config.sram_puf_j
        return self.config.sram_puf_j

    def boot_j(self, boot_energy_j: float) -> float:
        self.ledger.boot += boot_energy_j
        return boot_energy_j
