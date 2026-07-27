"""Phase H10 -- pydantic schema + YAML loader for ``configs/authentication.yaml``.

Mirrors the ``_StrictModel`` / per-file-pydantic-model / ``load_full_config``
convention used by every earlier phase (see ``fog/config/schema.py``,
``rf_pipeline/config/schema.py``, ``energy_simulation/config/schema.py``):
unknown keys are rejected so a stale or misspelled YAML field fails loudly
instead of being silently ignored.
"""

from __future__ import annotations

from enum import StrEnum
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CONFIG_PATH = PROJECT_ROOT / "configs" / "authentication.yaml"


class _StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", validate_assignment=True)


class AuthenticationMode(StrEnum):
    """Phase H5 dynamic security tiers, each with its own RF confidence bar."""

    HIGH_SECURITY = "high_security"
    NORMAL = "normal"
    LOW_ENERGY = "low_energy"
    ADAPTIVE = "adaptive"
    """Not a fixed tier: :class:`AuthenticationEngine` picks HIGH_SECURITY / NORMAL /
    LOW_ENERGY per-packet from the live energy reading (see ``energy_threshold``)."""


class EnergyMonitorType(StrEnum):
    SIMULATED = "simulated"
    INA219 = "ina219"


class RFSourceType(StrEnum):
    SYNTHETIC = "synthetic"
    FILE = "file"
    DIRECTORY = "directory"
    SIGMF = "sigmf"
    RTLSDR = "rtlsdr"


class ConfidenceThresholdConfig(_StrictModel):
    """Phase H5 -- per-mode Cφ acceptance bar."""

    high_security: float = 0.98
    normal: float = 0.95
    low_energy: float = 0.90

    @model_validator(mode="after")
    def _in_unit_interval(self) -> ConfidenceThresholdConfig:
        fields = (("high_security", self.high_security), ("normal", self.normal), ("low_energy", self.low_energy))
        for name, value in fields:
            if not (0.0 <= value <= 1.0):
                raise ValueError(f"confidence_threshold.{name} must be in [0, 1], got {value}")
        return self

    def for_mode(self, mode: AuthenticationMode) -> float:
        if mode is AuthenticationMode.ADAPTIVE:
            raise ValueError("ADAPTIVE is not a concrete mode; resolve it to a concrete mode first")
        return {
            AuthenticationMode.HIGH_SECURITY: self.high_security,
            AuthenticationMode.NORMAL: self.normal,
            AuthenticationMode.LOW_ENERGY: self.low_energy,
        }[mode]


class BurstDetectionConfig(_StrictModel):
    """Passed straight through to ``ehclap_rf_original.rf_preprocess.detect_bursts``."""

    block_size: int = 4096
    threshold_mad: float = 8.0
    min_gap_ms: float = 120.0
    pad_ms: float = 30.0
    window_ms: float = 120.0


class SpectrogramConfig(_StrictModel):
    """Passed straight through to ``ehclap_rf_original.rf_preprocess.stft_image``."""

    nperseg: int = 1024
    noverlap: int = 768
    crop_width: int = 128
    crop_height: int = 128
    use_adjacent_ratio: bool = True

    @property
    def crop_size(self) -> tuple[int, int]:
        return (self.crop_height, self.crop_width)


class RFCaptureConfig(_StrictModel):
    """Phase H10 -- RTL-SDR / IQ source selection.

    ``source_type: synthetic`` works today with no hardware (mirrors
    ``rf_pipeline.io.synthetic_source.SyntheticIQSource``); flip to
    ``rtlsdr`` once ``rf_pipeline/io/rtlsdr_source.py`` grows a real
    implementation -- no other field or code path changes.
    """

    source_type: RFSourceType = RFSourceType.SYNTHETIC
    rtl_sdr_sample_rate: float = 2_000_000.0
    capture_duration: float = 0.12
    gain: float | None = None
    center_freq_hz: float = 433_000_000.0
    device_index: int = 0
    params: dict[str, Any] = Field(default_factory=dict)
    """Extra source-specific params (e.g. ``path``/``root`` for file/directory sources)."""


class RFModelConfig(_StrictModel):
    """Phase H1 -- trained CNN checkpoint (``experiment3`` Phase G format)."""

    model_path: str = "experiment3/runs/checkpoints/best_model.pt"
    device: str = "auto"
    keep_spectrograms: bool = False
    scratch_dir: str = "authentication/data/spectrograms"


class EnergyConfig(_StrictModel):
    """Phase H10 -- live energy context (voltage/current/power)."""

    monitor_type: EnergyMonitorType = EnergyMonitorType.SIMULATED
    energy_threshold: float = 3.3
    """Minimum acceptable bus voltage (V); also the ADAPTIVE-mode LOW_ENERGY cutover."""
    nominal_voltage_v: float = 3.7
    min_voltage_v: float = 3.0
    load_current_a: float = 0.03
    i2c_bus: int = 1
    i2c_address: int = 0x40


class ReplayDetectorConfig(_StrictModel):
    """Phase H8 -- coarse packet-id/timestamp dedup at the fusion layer.

    Complements (does not replace) ``fog.replay.protection.ReplayProtector``,
    which already guards the protocol layer (nonce/sequence/sliding-window)
    upstream, inside ``fog.core.processor.PacketProcessor``.
    """

    timeout_s: float = 30.0
    max_entries: int = 100_000


class NodeMappingConfig(_StrictModel):
    """Maps a LoRa protocol ``node_id`` to the RF-fingerprint class name the
    Phase G CNN was trained on (``experiment3/configs/train.yaml``'s
    ``class_names``)."""

    node_id_to_rf_class: dict[int, str] = Field(
        default_factory=lambda: {1: "node1", 2: "node2", 3: "node3"}
    )


class AuthenticationConfig(_StrictModel):
    """``configs/authentication.yaml`` -- the Phase H fusion-layer config."""

    authentication_mode: AuthenticationMode = AuthenticationMode.NORMAL
    confidence_threshold: ConfidenceThresholdConfig = Field(default_factory=ConfidenceThresholdConfig)
    energy: EnergyConfig = Field(default_factory=EnergyConfig)
    model: RFModelConfig = Field(default_factory=RFModelConfig)
    rf_capture: RFCaptureConfig = Field(default_factory=RFCaptureConfig)
    burst_detection: BurstDetectionConfig = Field(default_factory=BurstDetectionConfig)
    spectrogram: SpectrogramConfig = Field(default_factory=SpectrogramConfig)
    replay: ReplayDetectorConfig = Field(default_factory=ReplayDetectorConfig)
    node_mapping: NodeMappingConfig = Field(default_factory=NodeMappingConfig)
    always_run_rf_capture: bool = False
    """If False (default), RF capture/CNN inference is skipped for packets that
    already failed protocol authentication -- there is nothing left to accept."""
    require_rf_match: bool = True
    """If True, the CNN's predicted class must match the claimed node_id's
    mapped class, not just clear the confidence bar."""
    decisions_csv_path: str = "authentication/data/decisions.csv"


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


def load_authentication_config(path: Path | str | None = None) -> AuthenticationConfig:
    """Load and validate ``configs/authentication.yaml`` (or a given path)."""
    resolved = Path(path) if path is not None else DEFAULT_CONFIG_PATH
    return AuthenticationConfig.model_validate(load_yaml(resolved))


def resolve_path(path: Path | str) -> Path:
    """Public helper so other Phase H modules resolve config-relative paths consistently."""
    return _resolve(Path(path))
