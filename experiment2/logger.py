"""Experiment 2 -- timing-window abstraction and the INA219 power logger.

Two swappable seams, mirroring the "simulation today, hardware-free; real
driver drops in later with zero caller changes" convention already used
throughout this repo (``authentication.energy_monitor.EnergyMonitor``,
``rf_pipeline.io.rtlsdr_source.RTLSDRIQSource``,
``fog.io.serial_source.SerialPacketSource``):

* :class:`TimingWindow` brackets one primitive execution. Today it is a
  plain software timer (:class:`SoftwareTimingWindow`); on real ESP32
  firmware, :class:`GPIOTimingWindow` would toggle a GPIO pin HIGH/LOW
  around the operation so a logic analyzer (or the INA219 host) can align
  its power trace to the exact operation window.
* :class:`INA219Logger` is the power-sample source. With
  ``simulation.enabled: true`` (the default -- no hardware required), it
  fabricates a plausible voltage/current/power trace per primitive from
  :class:`experiment2.config.SimulationConfig`. Flip ``simulation.enabled:
  false`` and set ``serial.port`` and it reads real INA219 samples streamed
  over UART instead -- :mod:`experiment2.energy` and everything downstream
  never notice the difference, since both modes speak the same
  :class:`~experiment2.models.EnergySample` type.
"""

from __future__ import annotations

import csv
import logging
import random
import time
from abc import ABC, abstractmethod
from pathlib import Path
from types import TracebackType
from typing import Self

from experiment2.config import Experiment2Config, LoggerMode, TimingBackend
from experiment2.models import FIELDS, EnergySample, IterationRecord

logger = logging.getLogger(__name__)


# --------------------------------------------------------------------------
# TimingWindow
# --------------------------------------------------------------------------
class TimingWindowError(RuntimeError):
    """Raised for begin()/end() misuse of a :class:`TimingWindow`."""


class TimingWindow(ABC):
    """Brackets one primitive execution and reports its elapsed time."""

    @abstractmethod
    def begin(self) -> None:
        """Mark the start of the timed window."""

    @abstractmethod
    def end(self) -> float:
        """Mark the end of the timed window; return elapsed seconds."""


class SoftwareTimingWindow(TimingWindow):
    """``time.perf_counter``-based timer -- works on any host, no hardware."""

    def __init__(self) -> None:
        self._started_at: float | None = None

    def begin(self) -> None:
        self._started_at = time.perf_counter()

    def end(self) -> float:
        if self._started_at is None:
            raise TimingWindowError("end() called before begin()")
        elapsed = time.perf_counter() - self._started_at
        self._started_at = None
        return elapsed


_GPIO_INSTALL_HINT = (
    "GPIOTimingWindow is a stub: no GPIO/RPi.GPIO or ESP32 firmware integration exists "
    "yet. Implement begin()/end() to drive `self.pin` HIGH at begin() and LOW at end() "
    "(e.g. via `RPi.GPIO.output(self.pin, GPIO.HIGH)`) so a logic analyzer or the "
    "INA219 host can align its trace to the exact operation window -- no other module "
    "needs to change once this is wired up (mirrors authentication/energy_monitor.py's "
    "INA219EnergyMonitor stub convention)."
)


class GPIOTimingWindow(TimingWindow):
    """Future: toggles a GPIO pin HIGH/LOW around the primitive. Not yet implemented."""

    def __init__(self, pin: int = 17) -> None:
        self.pin = pin

    def begin(self) -> None:
        raise NotImplementedError(_GPIO_INSTALL_HINT)

    def end(self) -> float:
        raise NotImplementedError(_GPIO_INSTALL_HINT)


def create_timing_window(config: Experiment2Config) -> TimingWindow:
    """Build the active :class:`TimingWindow` from configuration alone."""
    if config.timing.backend == TimingBackend.SOFTWARE:
        return SoftwareTimingWindow()
    if config.timing.backend == TimingBackend.GPIO:
        return GPIOTimingWindow(pin=config.timing.gpio.pin)
    raise ValueError(f"unknown timing backend {config.timing.backend!r}")


# --------------------------------------------------------------------------
# INA219Logger
# --------------------------------------------------------------------------
class INA219LoggerError(RuntimeError):
    """Raised for connection / read failures in :class:`INA219Logger`."""


_PRIMITIVE_CURRENT_FIELD = {
    "idle": "idle_current_a",
    "puf": "puf_current_a",
    "ascon": "ascon_current_a",
    "ecdh": "ecdh_current_a",
}

try:
    import serial as _pyserial
except ImportError:  # pragma: no cover - exercised only when pyserial is absent
    _pyserial = None


class INA219Logger:
    """Power-sample source for one primitive's benchmark run.

    ``mode`` is resolved once from ``config.simulation.enabled`` and then
    hidden behind the same ``start()``/``stop()``/``read()``/``sample()``
    surface in both cases -- see the module docstring.
    """

    def __init__(self, config: Experiment2Config, primitive: str = "idle") -> None:
        self.mode = LoggerMode.SIMULATED if config.simulation.enabled else LoggerMode.SERIAL
        self._sim_cfg = config.simulation
        self._serial_cfg = config.serial
        self._sampling_rate = config.sampling_rate
        self._primitive = primitive
        self._connected = False
        self._serial = None
        seed = config.seed + sum(primitive.encode("utf-8"))
        self._rng = random.Random(seed)
        current_field = _PRIMITIVE_CURRENT_FIELD.get(primitive, "idle_current_a")
        self._nominal_current_a: float = getattr(self._sim_cfg, current_field)

    @property
    def is_connected(self) -> bool:
        return self._connected

    def start(self) -> None:
        """Open the underlying transport (simulated model or real serial port)."""
        if self.mode == LoggerMode.SIMULATED:
            self._connected = True
            return
        if _pyserial is None:
            raise INA219LoggerError("pyserial is not installed; run `pip install pyserial` for serial mode")
        if not self._serial_cfg.port:
            raise INA219LoggerError("serial.port is not configured; set it in configs/experiment2.yaml")
        try:
            self._serial = _pyserial.Serial(
                port=self._serial_cfg.port, baudrate=self._serial_cfg.baudrate, timeout=self._serial_cfg.timeout_s
            )
        except _pyserial.SerialException as exc:
            raise INA219LoggerError(f"failed to open serial port {self._serial_cfg.port}: {exc}") from exc
        self._connected = True

    def stop(self) -> None:
        """Close the underlying transport."""
        if self._serial is not None:
            self._serial.close()
            self._serial = None
        self._connected = False

    def read(self) -> EnergySample:
        """One instantaneous voltage/current/power reading."""
        if not self._connected:
            raise INA219LoggerError("read() called before start()")
        if self.mode == LoggerMode.SIMULATED:
            return self._read_simulated()
        return self._read_serial()

    def sample(self, duration_s: float) -> list[EnergySample]:
        """Every sample the logger produced over a ``duration_s`` window,
        at (approximately) ``config.sampling_rate`` samples/second."""
        if not self._connected:
            raise INA219LoggerError("sample() called before start()")
        count = max(2, round(duration_s * self._sampling_rate))
        if self.mode == LoggerMode.SIMULATED:
            return self._sample_simulated(duration_s, count)
        return [self._read_serial() for _ in range(count)]

    def _read_simulated(self) -> EnergySample:
        voltage = max(0.0, self._sim_cfg.nominal_voltage_v + self._rng.gauss(0.0, self._sim_cfg.voltage_noise_v))
        current = max(0.0, self._nominal_current_a + self._rng.gauss(0.0, self._sim_cfg.current_noise_a))
        return EnergySample(timestamp=time.time(), voltage_v=voltage, current_a=current)

    def _sample_simulated(self, duration_s: float, count: int) -> list[EnergySample]:
        start = time.time()
        step = duration_s / (count - 1) if count > 1 else 0.0
        samples = []
        for i in range(count):
            voltage = max(0.0, self._sim_cfg.nominal_voltage_v + self._rng.gauss(0.0, self._sim_cfg.voltage_noise_v))
            current = max(0.0, self._nominal_current_a + self._rng.gauss(0.0, self._sim_cfg.current_noise_a))
            samples.append(EnergySample(timestamp=start + i * step, voltage_v=voltage, current_a=current))
        return samples

    def _read_serial(self) -> EnergySample:
        """Parses ``<voltage>,<current>[,<timestamp>]`` lines from the serial
        stream -- the format the ESP32 + INA219 firmware is expected to emit
        one reading per line."""
        if self._serial is None:
            raise INA219LoggerError("_read_serial() called before start()")
        line = self._serial.readline().decode("utf-8", errors="ignore").strip()
        if not line:
            raise INA219LoggerError(f"no data from serial port {self._serial_cfg.port} within timeout")
        parts = line.split(",")
        if len(parts) < 2:
            raise INA219LoggerError(f"malformed INA219 serial line: {line!r} (expected 'voltage,current[,timestamp]')")
        voltage, current = float(parts[0]), float(parts[1])
        timestamp = float(parts[2]) if len(parts) > 2 else time.time()
        return EnergySample(timestamp=timestamp, voltage_v=voltage, current_a=current)

    @staticmethod
    def save_csv(samples: list[EnergySample], path: Path | str) -> Path:
        """Dump a raw sample trace for offline inspection/debugging (distinct
        from the per-iteration results CSV -- see :class:`ResultsWriter` for that)."""
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", newline="", encoding="utf-8") as fh:
            writer = csv.writer(fh)
            writer.writerow(["timestamp", "voltage_v", "current_a", "power_w"])
            for s in samples:
                writer.writerow([s.timestamp, s.voltage_v, s.current_a, s.power_w])
        return path

    def __enter__(self) -> Self:
        self.start()
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.stop()


# --------------------------------------------------------------------------
# ResultsWriter
# --------------------------------------------------------------------------
class ResultsWriter:
    """Appends :class:`~experiment2.models.IterationRecord` rows to a per-primitive CSV.

    Mirrors ``authentication.decision_logger.DecisionLogger``: header written
    once, one flushed row per iteration so a benchmark run can be
    interrupted without losing already-completed iterations.
    """

    def __init__(self, csv_path: Path | str) -> None:
        self.path = Path(csv_path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        is_new = not self.path.exists() or self.path.stat().st_size == 0
        self._file = self.path.open("a", newline="", encoding="utf-8")
        self._writer = csv.DictWriter(self._file, fieldnames=FIELDS)
        if is_new:
            self._writer.writeheader()
            self._file.flush()

    def log(self, record: IterationRecord) -> None:
        self._writer.writerow(record.to_row())
        self._file.flush()

    def close(self) -> None:
        self._file.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()
