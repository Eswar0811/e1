"""Experiment 5 -- pydantic schema + YAML loader for ``configs/experiment5.yaml``.

Mirrors the ``_StrictModel`` / per-file-pydantic-model / ``load_*_config``
convention used throughout the repo (see ``experiment1/config.py``,
``experiment2/config.py``). ``PUFConfig.ecc`` reuses
``experiment1.config.ECCConfig`` directly rather than redefining an
equivalent schema -- Experiment 5 never re-specifies an ECC backend of its
own, it characterizes whichever one Experiment 1 uses.
"""

from __future__ import annotations

from enum import StrEnum
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator

from experiment1.config import ECCConfig

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CONFIG_PATH = PROJECT_ROOT / "configs" / "experiment5.yaml"


class _StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", validate_assignment=True)


class ThresholdMethod(StrEnum):
    """Statistical method :class:`~experiment5.thresholds.ThresholdEngine` uses
    to turn a distribution of observed RF-confidence/BER values into a bar."""

    PERCENTILE = "percentile"
    GAUSSIAN = "gaussian"
    MAD = "mad"


class SerialConfig(_StrictModel):
    """Real hardware transport, used only when ``simulation.enabled: false``."""

    port: str | None = None
    baudrate: int = 115200
    timeout_s: float = 5.0


class SimulationConfig(_StrictModel):
    """Hardware-free stand-in for the voltage sweep. Reuses
    ``experiment1``'s real SRAM-PUF simulation and ``experiment3``'s real
    trained CNN -- only the *inputs* (a synthetic voltage/current/power
    trace, and how much noise to inject into a real spectrogram before
    inference) are synthetic, never the BER/confidence computation itself.
    """

    enabled: bool = False
    seed: int = 42
    nominal_voltage_v: float = 5.0
    voltage_noise_v: float = 0.02
    baseline_current_a: float = 0.03
    current_noise_a: float = 0.0005
    rf_noise_gain_per_volt_drop: float = 0.5
    """Softmax-temperature attenuation applied to the *real* CNN's logits,
    per volt below ``nominal_voltage_v`` (``alpha``, clamped to [0, 1]; the
    real forward pass's logits are scaled by ``1 - alpha`` before softmax).
    As ``alpha -> 1`` the output distribution smoothly approaches uniform
    (chance-level, ``1 / num_classes``) -- a standard, guaranteed-monotonic
    temperature-scaling technique, chosen over pixel-space noise injection
    because this repo's trained checkpoint turned out to be extremely
    saturated (confidence barely moves under additive Gaussian noise even
    at implausibly large magnitudes -- verified empirically). The
    classification decision and the base logits always come from a real,
    unmodified forward pass through ``experiment3``'s trained model; only
    the post-hoc temperature is Experiment-5-specific."""


class PUFConfig(_StrictModel):
    """Which PUF reference this run characterizes -- always via
    ``experiment1``'s real enrollment/reconstruction, never reimplemented.
    """

    board: str = "exp5-anchor"
    bit_length: int = 2048
    reference_source: str = "simulate"
    """``"simulate"``: enroll a fresh reference via
    ``experiment1.capture.SimulatedSRAMSource`` + ``experiment1.enrollment.EnrollmentEngine``
    (hardware-free). ``"experiment1"``: load an already-enrolled reference
    from ``experiment1/results/<board>/reference.csv`` (produced by
    ``ehclap-puf enroll``)."""
    ecc: ECCConfig = Field(default_factory=ECCConfig)
    sram_nominal_voltage_v: float = 3.3
    """The SRAM cells' own regulated supply rail at healthy bus voltage --
    NOT the same rail ``voltages:`` sweeps (that's the battery/bus voltage
    the firmware's INA219 measures, upstream of a regulator).
    ``puf_simulation.synthetic.generator``'s voltage-stress model is
    calibrated around a ~3.3V SRAM nominal, symmetrically in *either*
    direction (see ``puf_simulation.synthetic.noise.voltage_multiplier``) --
    feeding it a 4-5V bus voltage directly would model the SRAM as
    over-volted, not under-volted. See ``sram_voltage_gain``."""
    sram_voltage_gain: float = 1.0
    """Volts of *SRAM* supply stress per volt the bus voltage falls below
    ``simulation.nominal_voltage_v``. Default 1.0 (a simple 1:1 pass-through)
    is a deliberately simplified stand-in for a real regulator's dropout
    behavior (which would hold the SRAM rail flat until the bus voltage
    nears the regulator's dropout point, then track it) -- good enough to
    demonstrate the analysis pipeline, not a validated hardware model."""

    @field_validator("reference_source")
    @classmethod
    def _valid_reference_source(cls, v: str) -> str:
        if v not in ("simulate", "experiment1"):
            raise ValueError(f"reference_source must be 'simulate' or 'experiment1', got {v!r}")
        return v


class RFConfig(_StrictModel):
    """RF fingerprint confidence source -- always ``experiment3``'s real
    trained CNN + confidence extraction, never reimplemented."""

    checkpoint_path: str = "experiment3/runs/checkpoints/best_model.pt"
    spectrogram_dir: str = "ehclap_rf_original/node1_dataset/spectrograms"
    device: str = "auto"


class ThresholdConfig(_StrictModel):
    """Statistical method + parameters for automatic threshold derivation
    (:class:`experiment5.thresholds.ThresholdEngine`). Two tiers -- a
    stricter "full" bar and a looser "normal" bar -- feed
    :class:`experiment5.thresholds.VoltageDecisionEngine`'s FULL/NORMAL/LIGHT policy."""

    method: ThresholdMethod = ThresholdMethod.PERCENTILE
    rf_percentile_normal: float = 0.05
    rf_percentile_full: float = 0.50
    ber_percentile_normal: float = 0.95
    ber_percentile_full: float = 0.50
    gaussian_k_normal: float = 2.0
    gaussian_k_full: float = 0.5
    mad_k_normal: float = 2.0
    mad_k_full: float = 0.5


class OutputConfig(_StrictModel):
    output_dir: str = "experiment5/results"
    raw_dir: str = "experiment5/results/raw"
    plots_dir: str = "experiment5/results/plots"


class PlotsConfig(_StrictModel):
    dpi: int = 150
    formats: list[str] = Field(default_factory=lambda: ["png"])
    figure_width_in: float = 8.0
    figure_height_in: float = 5.0


class Experiment5Config(_StrictModel):
    """``configs/experiment5.yaml`` -- Experiment 5's full configuration."""

    voltages: list[float] = Field(default_factory=lambda: [5.00, 4.80, 4.60, 4.40, 4.20, 4.00])
    captures_per_voltage: int = 100
    confidence_level: float = 0.95
    serial: SerialConfig = Field(default_factory=SerialConfig)
    simulation: SimulationConfig = Field(default_factory=SimulationConfig)
    puf: PUFConfig = Field(default_factory=PUFConfig)
    rf: RFConfig = Field(default_factory=RFConfig)
    thresholds: ThresholdConfig = Field(default_factory=ThresholdConfig)
    output: OutputConfig = Field(default_factory=OutputConfig)
    plots: PlotsConfig = Field(default_factory=PlotsConfig)

    @field_validator("voltages")
    @classmethod
    def _non_empty_voltages(cls, v: list[float]) -> list[float]:
        if not v:
            raise ValueError("voltages must not be empty")
        return v

    @field_validator("captures_per_voltage")
    @classmethod
    def _positive_captures(cls, v: int) -> int:
        if v <= 0:
            raise ValueError("captures_per_voltage must be a positive integer")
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


def load_experiment5_config(path: Path | str | None = None) -> Experiment5Config:
    """Load and validate ``configs/experiment5.yaml`` (or a given path)."""
    resolved = Path(path) if path is not None else DEFAULT_CONFIG_PATH
    return Experiment5Config.model_validate(load_yaml(resolved))


def resolve_path(path: Path | str) -> Path:
    """Public helper so other Experiment 5 modules resolve config-relative paths consistently."""
    return _resolve(Path(path))
