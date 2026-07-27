"""Live energy context (voltage/current/power) for the fusion layer.

No real INA219 driver exists anywhere in this repo yet (confirmed by
grep -- every hit is a docstring/comment promising a future measured trace,
see ``energy_simulation/core/models.py`` and ``fog/simulator/node.py``'s
0..100 scalar energy field). This module is therefore the first *live*,
per-packet reading interface, built against the same "hardware-free today,
one-file swap later" convention already established by
``fog.io.serial_source.SerialPacketSource`` and
``rf_pipeline.io.rtlsdr_source.RTLSDRIQSource``: :class:`SimulatedEnergyMonitor`
works today, :class:`INA219EnergyMonitor` is a documented stub that takes
over with zero changes to any caller once real hardware is wired in.
"""

from __future__ import annotations

import random
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from types import TracebackType
from typing import Self

from authentication.config import EnergyConfig, EnergyMonitorType


@dataclass(slots=True)
class EnergyReading:
    """One INA219-shaped observation: bus voltage, load current, power."""

    voltage_v: float
    current_a: float
    power_w: float
    timestamp: float = field(default_factory=time.time)


class EnergyMonitorError(RuntimeError):
    """Raised for connection / read failures in an EnergyMonitor."""


class EnergyMonitor(ABC):
    """Abstract live energy-telemetry source (mirrors ``fog.io.base.PacketSource``
    and ``rf_pipeline.io.base.IQSource``)."""

    def __init__(self) -> None:
        self._connected = False

    @property
    def is_connected(self) -> bool:
        return self._connected

    @abstractmethod
    def connect(self) -> None:
        """Open the underlying transport (I2C bus, simulated model, ...)."""

    @abstractmethod
    def disconnect(self) -> None:
        """Close the underlying transport."""

    @abstractmethod
    def read(self) -> EnergyReading:
        """Return the current voltage/current/power reading."""

    def __enter__(self) -> Self:
        self.connect()
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.disconnect()


class SimulatedEnergyMonitor(EnergyMonitor):
    """Hardware-free stand-in: a slowly discharging supercapacitor/battery model
    with small measurement noise, so ``authentication_mode: adaptive`` and the
    LOW_ENERGY confidence tier have something realistic to react to in
    simulation/testbed runs.

    Not a rewrite of ``energy_simulation`` (that package models a full
    multi-hour node lifecycle for offline analysis, not a live per-packet
    reading) -- this is a small, self-contained model scoped to what a live
    receiver needs to sample once per decision.
    """

    def __init__(
        self,
        config: EnergyConfig | None = None,
        *,
        nominal_voltage_v: float | None = None,
        min_voltage_v: float | None = None,
        load_current_a: float | None = None,
        discharge_per_read_v: float = 0.0008,
        noise_v: float = 0.01,
        noise_a: float = 0.002,
        seed: int | None = None,
    ) -> None:
        super().__init__()
        cfg = config
        self._nominal_voltage_v = (
            nominal_voltage_v if nominal_voltage_v is not None else (cfg.nominal_voltage_v if cfg else 3.7)
        )
        self._min_voltage_v = min_voltage_v if min_voltage_v is not None else (cfg.min_voltage_v if cfg else 3.0)
        self._load_current_a = (
            load_current_a if load_current_a is not None else (cfg.load_current_a if cfg else 0.03)
        )
        self._discharge_per_read_v = discharge_per_read_v
        self._noise_v = noise_v
        self._noise_a = noise_a
        self._rng = random.Random(seed)
        self._voltage_v = self._nominal_voltage_v
        self._reads = 0

    def connect(self) -> None:
        self._connected = True

    def disconnect(self) -> None:
        self._connected = False

    def read(self) -> EnergyReading:
        if not self._connected:
            raise EnergyMonitorError("read() called before connect()")
        self._reads += 1
        # Slow monotonic discharge (a LoRa TX draws down the cap/battery a
        # little each time) plus small measurement jitter, floored so the
        # simulated node never reports an unphysical negative voltage.
        self._voltage_v = max(self._min_voltage_v * 0.95, self._voltage_v - self._discharge_per_read_v)
        voltage = max(0.0, self._voltage_v + self._rng.gauss(0.0, self._noise_v))
        current = max(0.0, self._load_current_a + self._rng.gauss(0.0, self._noise_a))
        return EnergyReading(voltage_v=voltage, current_a=current, power_w=voltage * current)

    def recharge(self, to_voltage_v: float | None = None) -> None:
        """Test/demo helper: simulate a harvesting recharge event."""
        self._voltage_v = to_voltage_v if to_voltage_v is not None else self._nominal_voltage_v


_INSTALL_HINT = (
    "INA219EnergyMonitor is a stub: no INA219 hardware/driver integration exists yet. "
    "Install `adafruit-circuitpython-ina219` (or `smbus2` for a raw register read) and "
    "implement connect()/read()/disconnect() per this module's docstring -- no other "
    "module needs to change (mirrors rf_pipeline/io/rtlsdr_source.py's stub convention)."
)


class INA219EnergyMonitor(EnergyMonitor):
    """Live INA219 I2C energy monitor. Not yet implemented -- see module docstring.

    Implementation plan for when hardware is available (``pip install
    adafruit-circuitpython-ina219``)::

        import board
        from adafruit_ina219 import INA219

        def connect(self) -> None:
            self._i2c = board.I2C()
            self._device = INA219(self._i2c, addr=self.i2c_address)
            self._connected = True

        def read(self) -> EnergyReading:
            return EnergyReading(
                voltage_v=self._device.bus_voltage,
                current_a=self._device.current / 1000.0,
                power_w=self._device.power / 1000.0,
            )

        def disconnect(self) -> None:
            self._connected = False
    """

    def __init__(self, i2c_bus: int = 1, i2c_address: int = 0x40) -> None:
        super().__init__()
        self.i2c_bus = i2c_bus
        self.i2c_address = i2c_address

    def connect(self) -> None:
        raise NotImplementedError(_INSTALL_HINT)

    def disconnect(self) -> None:
        raise NotImplementedError(_INSTALL_HINT)

    def read(self) -> EnergyReading:
        raise NotImplementedError(_INSTALL_HINT)


def create_energy_monitor(config: EnergyConfig) -> EnergyMonitor:
    """Build the active :class:`EnergyMonitor` from configuration alone (mirrors
    ``rf_pipeline.io.factory.create_iq_source`` / ``fog.io.factory.create_packet_source``)."""
    if config.monitor_type == EnergyMonitorType.SIMULATED:
        return SimulatedEnergyMonitor(config)
    if config.monitor_type == EnergyMonitorType.INA219:
        return INA219EnergyMonitor(i2c_bus=config.i2c_bus, i2c_address=config.i2c_address)
    raise ValueError(f"unknown energy monitor type {config.monitor_type!r}")
