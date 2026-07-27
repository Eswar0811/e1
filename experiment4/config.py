"""Experiment 4 -- pydantic schema + YAML loader for ``configs/experiment4.yaml``.

Mirrors the ``_StrictModel`` / per-file-pydantic-model / ``load_*_config``
convention used throughout the repo (``experiment1/config.py``,
``experiment5/config.py``). Reuses ``puf_simulation.config.schema`` models
directly for the PUF/crypto sections rather than redefining equivalent
schemas.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from experiment4.sim24h.config import Sim24hConfig
from puf_simulation.config.schema import CryptoConfig, EnrollmentConfig, SyntheticConfig

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CONFIG_PATH = PROJECT_ROOT / "configs" / "experiment4.yaml"


class _StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", validate_assignment=True)


class ThresholdConfig(_StrictModel):
    """Voltage bands selecting FULL/NORMAL/LIGHT (do NOT hardcode these
    elsewhere -- see ``experiment4.mode_selector.ModeSelector``)."""

    low_threshold: float = 3.40
    high_threshold: float = 4.20

    @model_validator(mode="after")
    def _ordered(self) -> ThresholdConfig:
        if self.low_threshold >= self.high_threshold:
            raise ValueError(f"low_threshold ({self.low_threshold}) must be < high_threshold ({self.high_threshold})")
        return self


class EccConfig(_StrictModel):
    repetition_factor: int = 5
    secret_length_bits: int = 128


class PufConfig(_StrictModel):
    """Enrollment-time SRAM-PUF provisioning -- always via
    ``puf_simulation``'s real enrollment/reconstruction engines, never
    reimplemented (see ``experiment4/crypto/puf.py``)."""

    synthetic: SyntheticConfig = Field(default_factory=lambda: SyntheticConfig(memory_size_bytes=1024))
    enrollment: EnrollmentConfig = Field(default_factory=lambda: EnrollmentConfig(boot_count=20))
    ecc: EccConfig = Field(default_factory=EccConfig)
    crypto: CryptoConfig = Field(default_factory=lambda: CryptoConfig(key_length_bits=128, hkdf_info="ehclap-exp4-puf-key"))
    provisioning_seed: int = 4242


class EcdhConfig(_StrictModel):
    session_key_info: str = "ehclap-exp4-ecdh-session"
    session_key_length_bytes: int = 16


class EnergyBandConfig(_StrictModel):
    """One mode's simulated INA219 trace band -- reuses
    ``authentication.energy_monitor.SimulatedEnergyMonitor`` unchanged; only
    the band center/noise are Experiment-4-specific."""

    nominal_voltage_v: float
    min_voltage_v: float
    load_current_a: float = 0.03
    noise_v: float = 0.02
    noise_a: float = 0.002


class EnergyConfig(_StrictModel):
    full: EnergyBandConfig = Field(default_factory=lambda: EnergyBandConfig(nominal_voltage_v=4.35, min_voltage_v=4.20))
    normal: EnergyBandConfig = Field(default_factory=lambda: EnergyBandConfig(nominal_voltage_v=3.80, min_voltage_v=3.40))
    light: EnergyBandConfig = Field(default_factory=lambda: EnergyBandConfig(nominal_voltage_v=3.20, min_voltage_v=2.80))


class ChannelConfig(_StrictModel):
    """Synthetic RSSI/SNR + packet-loss + attack injection for the
    software-only run (mirrors ``fog.config.schema.SimulationConfig``)."""

    rssi_min: float = -110.0
    rssi_max: float = -50.0
    snr_min: float = -2.0
    snr_max: float = 14.0
    packet_loss_probability: float = 0.0
    forged_tag_probability: float = 0.05
    """Fraction of packets whose auth_tag/telemetry ciphertext is corrupted
    before reaching the fog -- an injected-attacker channel used to compute
    false-acceptance/false-rejection rates in ``experiment4/analysis.py``."""
    replay_probability: float = 0.0
    """Fraction of packets that resend a previously-sent raw frame verbatim
    (same sequence number/nonce/tag/payload) instead of building a new one
    -- exercises ``fog.replay.protection.ReplayProtector`` for real (see
    ``experiment4.runner._maybe_replay``). Defaults to 0.0 so existing
    callers/tests are unaffected; ``configs/experiment4.yaml`` sets a
    nonzero on-disk default."""


class TimingConfig(_StrictModel):
    """Per-mode authentication duration, used only to turn a telemetry
    power reading into an ``Energy_uJ`` figure
    (``energy_uj = power_w * duration_s * 1e6``).

    These are **real measured values**, not estimates: computed by
    :func:`experiment4.crypto.experiment2_energy.load_mode_timing` from
    experiment2's actual per-primitive benchmark logs
    (``experiment2/results/node*_{ascon,ecdh,puf,idle}.csv``, real board
    captures), summing each mode's real per-operation means per its
    operations list from the brief -- not a single blended guess. At the
    time these defaults were written that gave (see that function's
    docstring for the exact computation):

    * ``ascon``: 2950 samples, mean 103.56 us/op, 10.89 uJ/op
    * ``ecdh``:   361 samples, mean 223423.81 us/op, 82702.42 uJ/op
    * ``puf``:   2476 samples, mean 18.36 us/op, 1.91 uJ/op
    * ``idle``:  2600 samples, mean 100.93 us/op, 14.06 uJ/op -- LIGHT's
      no-crypto CRC/sequence-check-only baseline

    giving ``full_s = puf + ecdh + ascon``, ``normal_s = puf + ascon``,
    ``light_s = idle``. Re-derive via ``load_mode_timing("experiment2/results")``
    if experiment2's result logs are ever recaptured; this module has no
    live runtime dependency on those files (mirrors ``experiment5``'s
    "computed once, not a live dependency" convention for cross-experiment
    figures)."""

    light_s: float = 0.00010092611853846153
    normal_s: float = 0.00012192127690754854
    full_s: float = 0.22354573018445603


class RunConfig(_StrictModel):
    packets_per_mode: int = 300
    node_ids: list[int] = Field(default_factory=lambda: [1, 2, 3])
    seed: int = 20260723

    @field_validator("packets_per_mode")
    @classmethod
    def _positive(cls, v: int) -> int:
        if v <= 0:
            raise ValueError("packets_per_mode must be a positive integer")
        return v


class OutputConfig(_StrictModel):
    csv_directory: str = "experiment4/results"
    plot_directory: str = "experiment4/results/plots"
    results_filename: str = "experiment4_results.csv"
    summary_filename: str = "experiment4_summary.csv"


class PlotsConfig(_StrictModel):
    dpi: int = 150
    formats: list[str] = Field(default_factory=lambda: ["png"])
    figure_width_in: float = 8.0
    figure_height_in: float = 5.0


class Experiment4Config(_StrictModel):
    """``configs/experiment4.yaml`` -- Experiment 4's full configuration."""

    thresholds: ThresholdConfig = Field(default_factory=ThresholdConfig)
    puf: PufConfig = Field(default_factory=PufConfig)
    ecdh: EcdhConfig = Field(default_factory=EcdhConfig)
    energy: EnergyConfig = Field(default_factory=EnergyConfig)
    channel: ChannelConfig = Field(default_factory=ChannelConfig)
    timing: TimingConfig = Field(default_factory=TimingConfig)
    run: RunConfig = Field(default_factory=RunConfig)
    output: OutputConfig = Field(default_factory=OutputConfig)
    plots: PlotsConfig = Field(default_factory=PlotsConfig)
    sim24h: Sim24hConfig = Field(default_factory=Sim24hConfig)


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


def load_experiment4_config(path: Path | str | None = None) -> Experiment4Config:
    resolved = Path(path) if path is not None else DEFAULT_CONFIG_PATH
    return Experiment4Config.model_validate(load_yaml(resolved))


def resolve_path(path: Path | str) -> Path:
    return _resolve(Path(path))
