"""Pydantic schemas for every configuration file used by ``puf_simulation``.

Nothing else in the package should hardcode a tunable value -- it should
come from one of these models, loaded by :mod:`puf_simulation.config.loader`.
Mirrors the convention used by ``fog/config/schema.py``.
"""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

VALID_MEMORY_SIZES_BYTES: tuple[int, ...] = (256, 512, 1024, 2048, 4096, 8192)
VALID_KEY_LENGTHS_BITS: tuple[int, ...] = (128, 192, 256)


class ECCName(StrEnum):
    REPETITION = "repetition"
    BCH = "bch"
    REED_SOLOMON = "reed_solomon"


class KDFAlgorithm(StrEnum):
    HKDF_SHA256 = "hkdf-sha256"
    SHA256 = "sha256"


class _StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", validate_assignment=True)


# --------------------------------------------------------------------------
# config.yaml
# --------------------------------------------------------------------------
class AppConfig(_StrictModel):
    project_name: str = "eh-clap-puf-sim"
    seed: int = 42
    output_dir: str = "puf_simulation/datasets"
    reports_dir: str = "puf_simulation/reports"
    synthetic_config_path: str = "puf_simulation/config/synthetic.yaml"
    enrollment_config_path: str = "puf_simulation/config/enrollment.yaml"
    reconstruction_config_path: str = "puf_simulation/config/reconstruction.yaml"
    crypto_config_path: str = "puf_simulation/config/crypto.yaml"
    plots_config_path: str = "puf_simulation/config/plots.yaml"


# --------------------------------------------------------------------------
# synthetic.yaml
# --------------------------------------------------------------------------
class CellMixConfig(_StrictModel):
    stable_fraction: float = 0.70
    weak_fraction: float = 0.20
    unstable_fraction: float = 0.10

    @model_validator(mode="after")
    def _fractions_sum_to_one(self) -> CellMixConfig:
        total = self.stable_fraction + self.weak_fraction + self.unstable_fraction
        if abs(total - 1.0) > 1e-6:
            raise ValueError(f"cell_mix fractions must sum to 1.0, got {total}")
        return self


class FlipProbabilityRanges(_StrictModel):
    stable: tuple[float, float] = (0.0, 0.005)
    weak: tuple[float, float] = (0.005, 0.08)
    unstable: tuple[float, float] = (0.08, 0.5)


class EnvironmentModelConfig(_StrictModel):
    nominal_temperature_c: float = 25.0
    nominal_voltage_v: float = 3.3
    temperature_coefficient: float = 0.008
    voltage_coefficient: float = 0.6
    aging_bias_drift_per_kcycle: float = 0.0025
    max_aging_bias_bonus: float = 0.15


class SyntheticConfig(_StrictModel):
    memory_size_bytes: int = 1024
    seed: int = 42
    bias_range: tuple[float, float] = (0.02, 1.0)
    cell_mix: CellMixConfig = Field(default_factory=CellMixConfig)
    flip_probability_ranges: FlipProbabilityRanges = Field(default_factory=FlipProbabilityRanges)
    environment: EnvironmentModelConfig = Field(default_factory=EnvironmentModelConfig)

    @field_validator("memory_size_bytes")
    @classmethod
    def _valid_memory_size(cls, v: int) -> int:
        if v not in VALID_MEMORY_SIZES_BYTES:
            raise ValueError(f"memory_size_bytes must be one of {VALID_MEMORY_SIZES_BYTES}, got {v}")
        return v


# --------------------------------------------------------------------------
# enrollment.yaml
# --------------------------------------------------------------------------
class ReliabilityThresholds(_StrictModel):
    highly_reliable: float = 0.98
    reliable: float = 0.90
    weak: float = 0.75
    discard_below: float = 0.60


class EnrollmentConfig(_StrictModel):
    boot_count: int = 20
    device_id: str = "sim-device-0001"
    reliability_thresholds: ReliabilityThresholds = Field(default_factory=ReliabilityThresholds)
    reliability_mask_threshold: float = 0.90

    @field_validator("boot_count")
    @classmethod
    def _valid_boot_count(cls, v: int) -> int:
        if v < 3:
            raise ValueError("boot_count must be >= 3 (majority voting needs at least 3 observations)")
        return v


# --------------------------------------------------------------------------
# reconstruction.yaml
# --------------------------------------------------------------------------
class ECCConfig(_StrictModel):
    name: ECCName = ECCName.REPETITION
    repetition_factor: int = 5
    secret_length_bits: int = 128

    @field_validator("repetition_factor")
    @classmethod
    def _odd_repetition_factor(cls, v: int) -> int:
        if v % 2 == 0 or v < 1:
            raise ValueError(f"repetition_factor must be a positive odd integer, got {v}")
        return v


class MonteCarloConfig(_StrictModel):
    trials_per_level: int = 200
    noise_levels: list[float] = Field(default_factory=lambda: [0.0, 0.01, 0.02, 0.05, 0.08, 0.12, 0.2])
    base_seed: int = 1000


class ReconstructionConfig(_StrictModel):
    ecc: ECCConfig = Field(default_factory=ECCConfig)
    monte_carlo: MonteCarloConfig = Field(default_factory=MonteCarloConfig)
    max_residual_errors_warn: int = 2


# --------------------------------------------------------------------------
# crypto.yaml
# --------------------------------------------------------------------------
class CryptoConfig(_StrictModel):
    algorithm: KDFAlgorithm = KDFAlgorithm.HKDF_SHA256
    key_length_bits: int = 256
    hkdf_info: str = "eh-clap-v3-device-key"

    @field_validator("key_length_bits")
    @classmethod
    def _valid_key_length(cls, v: int) -> int:
        if v not in VALID_KEY_LENGTHS_BITS:
            raise ValueError(f"key_length_bits must be one of {VALID_KEY_LENGTHS_BITS}, got {v}")
        return v


# --------------------------------------------------------------------------
# plots.yaml
# --------------------------------------------------------------------------
class PlotsConfig(_StrictModel):
    dpi: int = 300
    formats: list[str] = Field(default_factory=lambda: ["png"])
    style: str = "seaborn-v0_8-whitegrid"
    palette: str = "deep"
    figure_width_in: float = 8.0
    figure_height_in: float = 5.0

    @field_validator("dpi")
    @classmethod
    def _min_dpi(cls, v: int) -> int:
        if v < 300:
            raise ValueError("dpi must be >= 300 for publication-quality output")
        return v
