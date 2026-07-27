"""Experiment 2 -- pydantic schema + YAML loader for ``configs/experiment2.yaml``.

Mirrors the ``_StrictModel`` / per-file-pydantic-model / ``load_*_config``
convention used throughout the repo (see ``authentication/config.py``,
``puf_simulation/config/schema.py``): unknown keys are rejected so a stale
or misspelled YAML field fails loudly instead of being silently ignored.
"""

from __future__ import annotations

from enum import StrEnum
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CONFIG_PATH = PROJECT_ROOT / "configs" / "experiment2.yaml"


class _StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", validate_assignment=True)


class LoggerMode(StrEnum):
    """Resolved from ``simulation.enabled`` -- see ``experiment2.logger.INA219Logger``."""

    SIMULATED = "simulated"
    SERIAL = "serial"


class TimingBackend(StrEnum):
    """Resolved by ``experiment2.logger.create_timing_window``."""

    SOFTWARE = "software"
    GPIO = "gpio"


class SerialConfig(_StrictModel):
    """Real INA219 transport, used only when ``simulation.enabled: false``."""

    port: str | None = None
    baudrate: int = 115200
    timeout_s: float = 1.0


class SimulationConfig(_StrictModel):
    """Hardware-free INA219 stand-in. ``enabled: true`` works with no wiring
    attached; per-primitive nominal currents are deliberately distinct so
    ``puf``/``ascon``/``ecdh`` produce visibly different simulated traces,
    matching the relative cost the real primitives are expected to have
    (SRAM read cheapest, ECDH most expensive).
    """

    enabled: bool = True
    nominal_voltage_v: float = 3.3
    voltage_noise_v: float = 0.010
    idle_current_a: float = 0.0040
    current_noise_a: float = 0.0003
    puf_current_a: float = 0.0060
    ascon_current_a: float = 0.0110
    ecdh_current_a: float = 0.0280


class GPIOConfig(_StrictModel):
    pin: int = 17


class TimingConfig(_StrictModel):
    backend: TimingBackend = TimingBackend.SOFTWARE
    gpio: GPIOConfig = Field(default_factory=GPIOConfig)


class PUFConfig(_StrictModel):
    """Passed straight through to ``puf_simulation.config.schema.SyntheticConfig``."""

    memory_size_bytes: int = 256


class AsconConfig(_StrictModel):
    """Sizes for the ASCON-128 encrypt+tag primitive (``experiment2.benchmarks.ASCONBenchmark``)."""

    variant: str = "Ascon-128"
    key_size_bytes: int = 16
    nonce_size_bytes: int = 16
    plaintext_size_bytes: int = 64
    associated_data_size_bytes: int = 16


class ECDHConfig(_StrictModel):
    """Curve for the ECDH-P256 key-agreement primitive (``experiment2.benchmarks.ECDHBenchmark``)."""

    curve: str = "secp256r1"


class IdleConfig(_StrictModel):
    """The baseline "do nothing" loop used to correct out MCU housekeeping power."""

    repetitions: int = 200
    duration_s: float = 0.005


class OutputConfig(_StrictModel):
    results_dir: str = "experiment2/results"
    plots_dir: str = "experiment2/results/plots"


class PlotsConfig(_StrictModel):
    dpi: int = 150
    formats: list[str] = Field(default_factory=lambda: ["png"])
    figure_width_in: float = 8.0
    figure_height_in: float = 5.0


class Experiment2Config(_StrictModel):
    """``configs/experiment2.yaml`` -- Experiment 2's full configuration."""

    repetitions: int = 1000
    warmup: int = 100
    sampling_rate: int = 1000
    seed: int = 42
    confidence_level: float = 0.95
    serial: SerialConfig = Field(default_factory=SerialConfig)
    simulation: SimulationConfig = Field(default_factory=SimulationConfig)
    timing: TimingConfig = Field(default_factory=TimingConfig)
    puf: PUFConfig = Field(default_factory=PUFConfig)
    ascon: AsconConfig = Field(default_factory=AsconConfig)
    ecdh: ECDHConfig = Field(default_factory=ECDHConfig)
    idle: IdleConfig = Field(default_factory=IdleConfig)
    output: OutputConfig = Field(default_factory=OutputConfig)
    plots: PlotsConfig = Field(default_factory=PlotsConfig)

    @field_validator("repetitions", "warmup", "sampling_rate")
    @classmethod
    def _positive(cls, v: int) -> int:
        if v <= 0:
            raise ValueError("must be a positive integer")
        return v

    @field_validator("confidence_level")
    @classmethod
    def _in_unit_interval(cls, v: float) -> float:
        if not (0.0 < v < 1.0):
            raise ValueError(f"confidence_level must be in (0, 1), got {v}")
        return v


def _resolve(path: Path) -> Path:
    return path if path.is_absolute() else (PROJECT_ROOT / path)


def load_yaml(path: Path) -> dict[str, Any]:
    resolved = _resolve(path)
    if not resolved.exists():
        raise FileNotFoundError(f"config file not found: {resolved}")
    with resolved.open("r", encoding="utf-8") as fh:
        data = yaml.safe_load(fh) or {}
    if not isinstance(data, dict):
        raise ValueError(f"{resolved} must contain a YAML mapping at the top level")
    return data


def load_experiment2_config(path: Path | str | None = None) -> Experiment2Config:
    """Load and validate ``configs/experiment2.yaml`` (or a given path)."""
    resolved = Path(path) if path is not None else DEFAULT_CONFIG_PATH
    return Experiment2Config.model_validate(load_yaml(resolved))


def resolve_path(path: Path | str) -> Path:
    """Public helper so other Experiment 2 modules resolve config-relative paths consistently."""
    return _resolve(Path(path))
