"""``Sim24hConfig`` -- pydantic schema for the 24h simulation's own knobs
(simulation resolution, attack mix, storage device, solar harvesting
profile, output location), nested under ``configs/experiment4.yaml``'s new
``sim24h:`` block. Mirrors the ``_StrictModel`` convention of
``experiment4/config.py``, and reuses ``energy_simulation.config.schema``'s
``BatteryConfig``/``HarvestingConfig`` directly rather than redefining
battery/harvesting schema (the same "reuse a sibling module's pydantic
model" pattern ``experiment4/config.py`` already uses for
``puf_simulation.config.schema``).
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from energy_simulation.config.schema import (
    BatteryConfig,
    HarvestingConfig,
    HarvestModel,
    StorageKind,
    SupercapConfig,
)
from experiment4.sim24h.harvest_profile import DEFAULT_SOLAR_BREAKPOINTS

_ALLOWED_RESOLUTIONS_S = (30, 60, 300)


class _StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", validate_assignment=True)


class AttackWeights(_StrictModel):
    """Packet-mix distribution (``experiment4.sim24h.attacks.draw_attack_type``
    reads this directly) -- must sum to 1.0."""

    normal: float = 0.85
    forgery: float = 0.05
    replay: float = 0.05
    tampering: float = 0.05

    @model_validator(mode="after")
    def _sums_to_one(self) -> AttackWeights:
        total = self.normal + self.forgery + self.replay + self.tampering
        if abs(total - 1.0) > 1e-6:
            raise ValueError(f"attack_weights must sum to 1.0, got {total}")
        return self

    def as_dict(self) -> dict[str, float]:
        return {"normal": self.normal, "forgery": self.forgery, "replay": self.replay, "tampering": self.tampering}


def _default_storage() -> BatteryConfig:
    """A supercapacitor whose voltage bounds bracket
    ``experiment4.config.ThresholdConfig``'s default 3.40/4.20 V thresholds,
    so a real day's harvest/consumption cycle actually visits all three
    FULL/NORMAL/LIGHT tiers instead of pinning to one. Matches this
    project's real hardware (5.5V-rated supercaps per the apparatus guide).
    """
    return BatteryConfig(
        kind=StorageKind.SUPERCAPACITOR,
        supercapacitor=SupercapConfig(
            capacitance_f=0.08,
            esr_ohm=0.05,
            leakage_current_a=5e-6,
            max_voltage_v=4.35,
            min_voltage_v=2.80,
            initial_voltage_v=4.20,
        ),
    )


def _default_harvesting() -> HarvestingConfig:
    """``panel_area_m2`` is deliberately tuned to this device's own energy
    budget (FULL-mode packets are dominated by ECDH, ~82.7 mJ each per real
    Experiment 2 measurements -- see ``experiment4/config.py``'s
    ``TimingConfig`` docstring) rather than left at
    ``energy_simulation.config.schema.HarvestingConfig``'s generic default
    (sized for a different, larger reference load), so peak-day harvest and
    worst-case FULL-mode consumption land on a comparable order of
    magnitude and the battery actually cycles across all three
    FULL/NORMAL/LIGHT thresholds over 24h instead of saturating at one
    tier."""
    return HarvestingConfig(
        model=HarvestModel.USER_PROFILE,
        user_profile=list(DEFAULT_SOLAR_BREAKPOINTS),
        panel_area_m2=2e-5,
        panel_efficiency=0.20,
    )


class Sim24hConfig(_StrictModel):
    """``configs/experiment4.yaml``'s ``sim24h:`` block."""

    resolution_s: int = 60
    attack_weights: AttackWeights = Field(default_factory=AttackWeights)
    storage: BatteryConfig = Field(default_factory=_default_storage)
    harvesting: HarvestingConfig = Field(default_factory=_default_harvesting)
    output_root: str = "experiment4/output/24h"

    @field_validator("resolution_s")
    @classmethod
    def _known_resolution(cls, v: int) -> int:
        if v not in _ALLOWED_RESOLUTIONS_S:
            raise ValueError(f"resolution_s must be one of {_ALLOWED_RESOLUTIONS_S}, got {v}")
        return v
