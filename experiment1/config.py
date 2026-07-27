"""Experiment 1 -- pydantic schema + YAML loader for ``configs/experiment1.yaml``.

Mirrors the ``_StrictModel`` / per-file-pydantic-model / ``load_*_config``
convention used throughout the repo (see ``authentication/config.py``,
``experiment2/config.py``, ``puf_simulation/config/schema.py``): unknown
keys are rejected so a stale or misspelled YAML field fails loudly instead
of being silently ignored.
"""

from __future__ import annotations

from enum import StrEnum
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CONFIG_PATH = PROJECT_ROOT / "configs" / "experiment1.yaml"


class _StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", validate_assignment=True)


class ECCName(StrEnum):
    """Mirrors ``puf_simulation.config.schema.ECCName`` -- translated to it
    at ECC-object construction time (see ``experiment1.enrollment.build_ecc``),
    so the real BCH/Reed-Solomon/repetition backends are never duplicated."""

    REPETITION = "repetition"
    BCH = "bch"
    REED_SOLOMON = "reed_solomon"


class KeyDerivationAlgorithm(StrEnum):
    SHA256 = "sha256"
    SHA3_256 = "sha3_256"
    BLAKE2S = "blake2s"


class SerialConfig(_StrictModel):
    """Real hardware transport, used only when ``simulation.enabled: false``."""

    baudrate: int = 115200
    timeout_s: float = 5.0
    ports: dict[str, str | None] = Field(default_factory=dict)
    """Board name -> serial port path (e.g. ``{"node01": "/dev/ttyUSB0"}``);
    unset (``null``) until the corresponding board is wired up."""


class SimulationConfig(_StrictModel):
    """Hardware-free stand-in for a real serial capture. Reuses
    ``puf_simulation.synthetic.generator.SRAMGenerator`` -- the same
    physical power-up bias/noise model already validated elsewhere in this
    repo, not a re-implementation.
    """

    enabled: bool = True
    seed: int = 42
    random_flip_prob: float = 0.02
    """Extra injected per-capture noise on top of the physical model, so
    repeated captures of the same simulated device differ across boots, as
    real cold boots would."""


class ECCConfig(_StrictModel):
    """Passed straight through to ``puf_simulation.helper_data.ecc.create_ecc``."""

    name: ECCName = ECCName.REPETITION
    repetition_factor: int = 5
    secret_length_bits: int = 128


class HelperDataConfig(_StrictModel):
    reliability_mask_threshold: float = 0.90
    """Minimum per-bit confidence (0 = metastable/50-50 across captures, 1 =
    identical in every capture) required to be eligible as an ECC codeword
    position."""


class KeyDerivationConfig(_StrictModel):
    algorithm: KeyDerivationAlgorithm = KeyDerivationAlgorithm.SHA256
    key_length_bits: int = 256


class OutputConfig(_StrictModel):
    output_dir: str = "experiment1/results"
    raw_dir: str = "experiment1/raw"
    plots_dir: str = "experiment1/results/plots"


class PlotsConfig(_StrictModel):
    dpi: int = 150
    formats: list[str] = Field(default_factory=lambda: ["png"])
    figure_width_in: float = 8.0
    figure_height_in: float = 5.0


class Experiment1Config(_StrictModel):
    """``configs/experiment1.yaml`` -- Experiment 1's full configuration."""

    boards: list[str] = Field(default_factory=lambda: ["node01", "node02", "node03"])
    captures_per_board: int = 100
    bit_length: int = 4096
    majority_threshold: float = 0.5
    confidence_level: float = 0.95
    serial: SerialConfig = Field(default_factory=SerialConfig)
    simulation: SimulationConfig = Field(default_factory=SimulationConfig)
    ecc: ECCConfig = Field(default_factory=ECCConfig)
    helper_data: HelperDataConfig = Field(default_factory=HelperDataConfig)
    key_derivation: KeyDerivationConfig = Field(default_factory=KeyDerivationConfig)
    output: OutputConfig = Field(default_factory=OutputConfig)
    plots: PlotsConfig = Field(default_factory=PlotsConfig)

    @field_validator("captures_per_board", "bit_length")
    @classmethod
    def _positive(cls, v: int) -> int:
        if v <= 0:
            raise ValueError("must be a positive integer")
        return v

    @field_validator("majority_threshold", "confidence_level")
    @classmethod
    def _in_unit_interval(cls, v: float) -> float:
        if not (0.0 < v < 1.0):
            raise ValueError(f"must be in (0, 1), got {v}")
        return v

    @field_validator("boards")
    @classmethod
    def _non_empty_boards(cls, v: list[str]) -> list[str]:
        if not v:
            raise ValueError("boards must not be empty")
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


def load_experiment1_config(path: Path | str | None = None) -> Experiment1Config:
    """Load and validate ``configs/experiment1.yaml`` (or a given path)."""
    resolved = Path(path) if path is not None else DEFAULT_CONFIG_PATH
    return Experiment1Config.model_validate(load_yaml(resolved))


def resolve_path(path: Path | str) -> Path:
    """Public helper so other Experiment 1 modules resolve config-relative paths consistently."""
    return _resolve(Path(path))
