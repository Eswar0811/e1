"""Phase E2 -- interchangeable energy-storage models.

Both a :class:`Supercapacitor` and a :class:`Battery` implement the
:class:`StorageDevice` interface so higher layers (node, scheduler, optimizer)
can be written once and run against either device without change. The
interface deals only in joules and a normalized state-of-charge; device
physics (ESR loss, leakage, charge/discharge efficiency, cutoff voltage) live
entirely behind it.

    absorb(energy_j, dt)  -> energy actually stored after losses
    deliver(energy_j)     -> True if the load could be served, else False (brown-out)
    apply_leakage(dt)     -> self-discharge over dt seconds
    energy_j / soc / voltage_v  -> current state

Swapping in measured INA219 capacity/ESR parameters later requires only new
config values, not code changes.
"""

from __future__ import annotations

from typing import Protocol

from energy_simulation.config.schema import BatteryCellConfig, BatteryConfig, StorageKind, SupercapConfig
from energy_simulation.core.math_utils import capacitor_energy_j, capacitor_voltage_v, clamp, mah_to_joules

_SECONDS_PER_DAY = 86400.0


class StorageDevice(Protocol):
    """Device-agnostic storage interface used by the whole pipeline."""

    @property
    def energy_j(self) -> float: ...

    @property
    def usable_energy_j(self) -> float:
        """Energy available above the brown-out cutoff."""
        ...

    @property
    def capacity_j(self) -> float:
        """Usable capacity between cutoff and full (denominator of ``soc``)."""
        ...

    @property
    def soc(self) -> float: ...

    @property
    def voltage_v(self) -> float: ...

    def absorb(self, energy_j: float, dt_s: float) -> float: ...

    def deliver(self, energy_j: float) -> bool: ...

    def apply_leakage(self, dt_s: float) -> float: ...


class Supercapacitor:
    """Ideal-capacitor energy store with ESR round-trip loss and leakage.

    Energy is E = 1/2 C V^2; usable energy is measured between the brown-out
    ``min_voltage_v`` and ``max_voltage_v``. A fraction of every charge/
    discharge is lost to the equivalent series resistance, and a constant
    leakage current slowly self-discharges the cap.
    """

    def __init__(self, config: SupercapConfig) -> None:
        self.config = config
        self._energy_j = capacitor_energy_j(config.capacitance_f, config.initial_voltage_v)
        self._full_j = capacitor_energy_j(config.capacitance_f, config.max_voltage_v)
        self._floor_j = capacitor_energy_j(config.capacitance_f, config.min_voltage_v)
        # ESR round-trip efficiency: derived from the loss at a nominal
        # charge/discharge current implied by ESR relative to load impedance.
        # Kept as a fixed, well-behaved factor in (0, 1].
        self._esr_efficiency = 1.0 / (1.0 + config.esr_ohm)

    @property
    def energy_j(self) -> float:
        return self._energy_j

    @property
    def usable_energy_j(self) -> float:
        return max(0.0, self._energy_j - self._floor_j)

    @property
    def capacity_j(self) -> float:
        return self._full_j - self._floor_j

    @property
    def soc(self) -> float:
        return clamp(self.usable_energy_j / self.capacity_j, 0.0, 1.0)

    @property
    def voltage_v(self) -> float:
        return capacitor_voltage_v(self.config.capacitance_f, self._energy_j)

    def absorb(self, energy_j: float, dt_s: float) -> float:
        if energy_j <= 0:
            return 0.0
        stored = energy_j * self._esr_efficiency
        room = self._full_j - self._energy_j
        stored = min(stored, room)
        self._energy_j += stored
        return stored

    def deliver(self, energy_j: float) -> bool:
        if energy_j <= 0:
            return True
        # The load must be drawn *through* the ESR, so the cap depletes by more.
        drawn = energy_j / self._esr_efficiency
        if self._energy_j - drawn < self._floor_j:
            return False
        self._energy_j -= drawn
        return True

    def apply_leakage(self, dt_s: float) -> float:
        # P_leak = V * I_leak; energy lost = P * dt, clamped to the cutoff floor.
        loss = self.voltage_v * self.config.leakage_current_a * dt_s
        loss = min(loss, max(0.0, self._energy_j - self._floor_j))
        self._energy_j -= loss
        return loss


class Battery:
    """Coulomb-counted battery with charge/discharge efficiency, self-discharge,
    and a cutoff voltage below which no energy can be delivered.

    Voltage is modeled as a simple linear map from SoC between the cutoff and
    nominal voltage -- adequate for energy accounting and directly replaceable
    by a measured discharge curve later.
    """

    def __init__(self, config: BatteryCellConfig) -> None:
        self.config = config
        self._full_j = mah_to_joules(config.capacity_mah, config.nominal_voltage_v)
        self._energy_j = config.initial_soc * self._full_j

    @property
    def energy_j(self) -> float:
        return self._energy_j

    @property
    def usable_energy_j(self) -> float:
        return self._energy_j

    @property
    def capacity_j(self) -> float:
        return self._full_j

    @property
    def soc(self) -> float:
        return clamp(self._energy_j / self._full_j, 0.0, 1.0)

    @property
    def voltage_v(self) -> float:
        cutoff, nominal = self.config.cutoff_voltage_v, self.config.nominal_voltage_v
        return cutoff + (nominal - cutoff) * self.soc

    def absorb(self, energy_j: float, dt_s: float) -> float:
        if energy_j <= 0:
            return 0.0
        stored = energy_j * self.config.charge_efficiency
        room = self._full_j - self._energy_j
        stored = min(stored, room)
        self._energy_j += stored
        return stored

    def deliver(self, energy_j: float) -> bool:
        if energy_j <= 0:
            return True
        drawn = energy_j / self.config.discharge_efficiency
        if self.voltage_v <= self.config.cutoff_voltage_v or self._energy_j - drawn < 0.0:
            return False
        self._energy_j -= drawn
        return True

    def apply_leakage(self, dt_s: float) -> float:
        per_second = self.config.self_discharge_per_day / _SECONDS_PER_DAY
        loss = self._energy_j * per_second * dt_s
        loss = min(loss, self._energy_j)
        self._energy_j -= loss
        return loss


def create_storage(config: BatteryConfig) -> StorageDevice:
    """Factory: build the storage device selected by ``config.kind``."""
    if config.kind is StorageKind.SUPERCAPACITOR:
        return Supercapacitor(config.supercapacitor)
    if config.kind is StorageKind.BATTERY:
        return Battery(config.battery)
    raise ValueError(f"unknown storage kind: {config.kind}")  # pragma: no cover
