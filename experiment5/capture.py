"""Experiment 5 -- voltage-sweep telemetry capture: real serial protocol +
hardware-free simulation.

Two swappable seams, mirroring the convention used throughout this repo
(``experiment1.capture.SRAMSource``, ``experiment2.logger.INA219Logger``):

* :class:`SerialVoltageSource` speaks ``firmware/experiment5_sender.ino``'s
  ``CSV,...`` protocol over USB serial.
* :class:`SimulatedVoltageSource` fabricates a plausible voltage/current/
  power trace around a configured target voltage, with no hardware
  attached.

:class:`VoltageCapture` is the orchestrator both sources plug into: it
drives ``captures_per_voltage`` readings at each configured voltage and
persists raw telemetry CSVs under ``<output.raw_dir>/<voltage_label>.csv``.
Note what this module deliberately does **not** do: it never computes RF
confidence or PUF BER -- the firmware can't (no CNN, no host-stored PUF
reference), so those are filled in afterward by
:mod:`experiment5.analyzer`. See ``experiment5/README.md``'s "Serial
protocol vs. enriched CSV" section.
"""

from __future__ import annotations

import csv
import logging
import time
from abc import ABC, abstractmethod
from pathlib import Path
from types import TracebackType
from typing import Self

from experiment5.config import Experiment5Config
from experiment5.models import VoltageCaptureRecord

logger = logging.getLogger(__name__)


class VoltageCaptureError(RuntimeError):
    """Raised for connection / protocol / validation failures."""


def _voltage_label(voltage_v: float) -> str:
    return f"V{voltage_v:.2f}"


class VoltageSource(ABC):
    """Abstract voltage/current/power telemetry source for one target voltage."""

    def __init__(self, target_voltage_v: float) -> None:
        self.target_voltage_v = target_voltage_v
        self._connected = False

    @property
    def is_connected(self) -> bool:
        return self._connected

    @abstractmethod
    def connect(self) -> None:
        """Open the underlying transport (serial port or simulated model)."""

    @abstractmethod
    def disconnect(self) -> None:
        """Close the underlying transport."""

    @abstractmethod
    def read_capture(self, capture_index: int) -> VoltageCaptureRecord:
        """Block until one telemetry reading is available."""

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


class SimulatedVoltageSource(VoltageSource):
    """Hardware-free stand-in: a supply held near ``target_voltage_v`` with
    small measurement ripple/noise -- deterministically seeded so repeated
    runs are reproducible."""

    def __init__(self, config: Experiment5Config, target_voltage_v: float) -> None:
        super().__init__(target_voltage_v)
        import random

        self._sim_cfg = config.simulation
        seed = config.simulation.seed + int(round(target_voltage_v * 100))
        self._rng = random.Random(seed)
        self._device_id = f"SIM{config.simulation.seed & 0xFFFFFFFF:08X}"

    def connect(self) -> None:
        self._connected = True

    def disconnect(self) -> None:
        self._connected = False

    def read_capture(self, capture_index: int) -> VoltageCaptureRecord:
        if not self._connected:
            raise VoltageCaptureError("read_capture() called before connect()")
        voltage = max(0.0, self.target_voltage_v + self._rng.gauss(0.0, self._sim_cfg.voltage_noise_v))
        current = max(0.0, self._sim_cfg.baseline_current_a + self._rng.gauss(0.0, self._sim_cfg.current_noise_a))
        power = voltage * current
        duration_s = 0.001
        return VoltageCaptureRecord(
            voltage_label=_voltage_label(self.target_voltage_v),
            capture_index=capture_index,
            timestamp_ms=int(time.time() * 1000),
            voltage_v=voltage,
            current_a=current,
            power_w=power,
            energy_j=power * duration_s,
            device_id=self._device_id,
            source="simulated",
        )


try:
    import serial as _pyserial
except ImportError:  # pragma: no cover - exercised only when pyserial is absent
    _pyserial = None

_REQUIRED_FIELDS = 7  # label, timestamp_ms, voltage_v, current_a, power_w, energy_j, device_id


class SerialVoltageSource(VoltageSource):
    """Speaks ``firmware/experiment5_sender.ino``'s real serial protocol::

        CSV,<label>,<timestamp_ms>,<voltage_v>,<current_a>,<power_w>,<energy_j>,<device_id>

    Any other line (the firmware's own INFO/WARN/ERROR logging) is skipped
    while scanning for a line starting with ``CSV,``.
    """

    def __init__(self, config: Experiment5Config, target_voltage_v: float) -> None:
        super().__init__(target_voltage_v)
        self._port = config.serial.port
        self._baudrate = config.serial.baudrate
        self._timeout_s = config.serial.timeout_s
        self._serial = None

    def connect(self) -> None:
        if _pyserial is None:
            raise VoltageCaptureError("pyserial is not installed; run `pip install pyserial` for real hardware capture")
        if not self._port:
            raise VoltageCaptureError("serial.port is not configured; set it in configs/experiment5.yaml")
        try:
            self._serial = _pyserial.Serial(port=self._port, baudrate=self._baudrate, timeout=self._timeout_s)
        except _pyserial.SerialException as exc:
            raise VoltageCaptureError(f"failed to open serial port {self._port}: {exc}") from exc
        self._connected = True

    def disconnect(self) -> None:
        if self._serial is not None:
            self._serial.close()
            self._serial = None
        self._connected = False

    def _readline(self) -> str:
        if self._serial is None:
            raise VoltageCaptureError("_readline() called before connect()")
        raw = self._serial.readline()
        return raw.decode("utf-8", errors="ignore").strip()

    def read_capture(self, capture_index: int) -> VoltageCaptureRecord:
        if not self._connected:
            raise VoltageCaptureError("read_capture() called before connect()")

        line = self._readline()
        while line and not line.startswith("CSV,"):
            logger.debug("skipping non-CSV line: %s", line)
            line = self._readline()
        if not line:
            raise VoltageCaptureError(f"port timed out ({self._timeout_s}s) before a CSV, line arrived")

        parts = line.split(",")[1:]  # drop the "CSV" tag itself
        if len(parts) < _REQUIRED_FIELDS:
            raise VoltageCaptureError(f"malformed CSV line (expected {_REQUIRED_FIELDS} fields): {line!r}")

        label, timestamp_ms, voltage_v, current_a, power_w, energy_j, device_id = parts[:_REQUIRED_FIELDS]
        return VoltageCaptureRecord(
            voltage_label=label,
            capture_index=capture_index,
            timestamp_ms=int(timestamp_ms),
            voltage_v=float(voltage_v),
            current_a=float(current_a),
            power_w=float(power_w),
            energy_j=float(energy_j),
            device_id=device_id,
            source="serial",
        )


def create_voltage_source(config: Experiment5Config, target_voltage_v: float) -> VoltageSource:
    """Build the active :class:`VoltageSource` from configuration alone."""
    if config.simulation.enabled:
        return SimulatedVoltageSource(config, target_voltage_v)
    return SerialVoltageSource(config, target_voltage_v)


_FIELDS = (
    "voltage_label",
    "capture_index",
    "timestamp_ms",
    "voltage_v",
    "current_a",
    "power_w",
    "energy_j",
    "device_id",
    "source",
)


class VoltageCapture:
    """Drives ``captures_per_voltage`` telemetry readings at every
    configured voltage and persists raw CSVs.
    """

    def __init__(self, config: Experiment5Config) -> None:
        self.config = config

    def _raw_dir(self) -> Path:
        from experiment5.config import resolve_path

        path = resolve_path(Path(self.config.output.raw_dir))
        path.mkdir(parents=True, exist_ok=True)
        return path

    def capture_voltage(self, voltage_v: float, count: int | None = None) -> list[VoltageCaptureRecord]:
        """Run ``count`` (default ``config.captures_per_voltage``) telemetry
        readings at ``voltage_v``, persisting them as they arrive."""
        n = count if count is not None else self.config.captures_per_voltage
        records: list[VoltageCaptureRecord] = []
        with create_voltage_source(self.config, voltage_v) as source:
            for i in range(n):
                record = source.read_capture(i)
                records.append(record)
        self._persist(records, voltage_v)
        logger.info("captured %d readings at %.2fV", len(records), voltage_v)
        return records

    def capture_all(self, voltages: list[float] | None = None) -> dict[float, list[VoltageCaptureRecord]]:
        """Run :meth:`capture_voltage` for every voltage in ``voltages`` (default: ``config.voltages``)."""
        targets = voltages if voltages is not None else self.config.voltages
        return {v: self.capture_voltage(v) for v in targets}

    def _persist(self, records: list[VoltageCaptureRecord], voltage_v: float) -> Path:
        out_path = self._raw_dir() / f"{_voltage_label(voltage_v)}.csv"
        with out_path.open("w", newline="", encoding="utf-8") as fh:
            writer = csv.DictWriter(fh, fieldnames=_FIELDS)
            writer.writeheader()
            for record in records:
                writer.writerow(record.to_dict())
        return out_path
