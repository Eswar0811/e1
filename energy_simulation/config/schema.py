"""Pydantic schemas for every configuration file used by ``energy_simulation``.

Nothing else in the package should hardcode a tunable value -- it should come
from one of these models, loaded by :mod:`energy_simulation.config.loader`.
Mirrors the strict-model convention used by ``fog/config/schema.py`` and
``puf_simulation/config/schema.py``: unknown keys are rejected so a stale or
misspelled YAML field fails loudly rather than being silently ignored.

The six files map onto the phases of the framework:

* ``config.yaml``          -- top-level app + paths (which other files to load)
* ``harvesting.yaml``      -- Phase E1 solar harvesting model
* ``battery.yaml``         -- Phase E2 storage (supercapacitor / battery)
* ``authentication.yaml``  -- Phase E5 adaptive authentication policy + E6 Lyapunov
* ``simulation.yaml``      -- Phases E3/E4/E7 node energy costs, state machine, engine
* ``plots.yaml``           -- Phase E10 publication-quality figure settings
"""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class HarvestModel(StrEnum):
    """Phase E1 harvesting profile selector."""

    CONSTANT = "constant"
    SINUSOIDAL = "sinusoidal"
    MEASURED = "measured"
    USER_PROFILE = "user_profile"


class StorageKind(StrEnum):
    """Phase E2 storage device selector."""

    SUPERCAPACITOR = "supercapacitor"
    BATTERY = "battery"


class AuthLevel(StrEnum):
    """Phase E5 adaptive authentication strength tiers (strongest -> weakest)."""

    CRITICAL = "critical"
    HIGH = "high"
    NORMAL = "normal"
    LOW = "low"
    MINIMAL = "minimal"


class OptimizerStrategy(StrEnum):
    """Phase E6 pluggable decision strategy selector."""

    LYAPUNOV = "lyapunov"
    GREEDY = "greedy"
    THRESHOLD = "threshold"


class _StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", validate_assignment=True)


# --------------------------------------------------------------------------
# config.yaml
# --------------------------------------------------------------------------
class AppConfig(_StrictModel):
    project_name: str = "eh-clap-energy-sim"
    seed: int = 42
    output_dir: str = "energy_simulation/datasets"
    reports_dir: str = "energy_simulation/reports"
    harvesting_config_path: str = "energy_simulation/config/harvesting.yaml"
    battery_config_path: str = "energy_simulation/config/battery.yaml"
    authentication_config_path: str = "energy_simulation/config/authentication.yaml"
    simulation_config_path: str = "energy_simulation/config/simulation.yaml"
    plots_config_path: str = "energy_simulation/config/plots.yaml"


# --------------------------------------------------------------------------
# harvesting.yaml  (Phase E1)
# --------------------------------------------------------------------------
class CloudConfig(_StrictModel):
    """Multiplicative cloud attenuation applied on top of the base irradiance."""

    enabled: bool = False
    attenuation: float = Field(0.4, ge=0.0, le=1.0, description="Fraction of irradiance blocked at full cloud cover.")
    coverage: float = Field(0.5, ge=0.0, le=1.0, description="Mean cloud coverage 0..1.")


class WeatherNoiseConfig(_StrictModel):
    """Random multiplicative weather variation (bounded, mean-preserving-ish)."""

    enabled: bool = False
    sigma: float = Field(0.1, ge=0.0, description="Std-dev of the log-normal-ish multiplicative noise.")
    floor: float = Field(0.0, ge=0.0, le=1.0, description="Lower clamp on the noise multiplier.")


class HarvestingConfig(_StrictModel):
    model: HarvestModel = HarvestModel.SINUSOIDAL

    # Panel physics (shared by all models).
    panel_area_m2: float = Field(0.005, gt=0.0, description="Solar panel active area (m^2).")
    panel_efficiency: float = Field(0.20, gt=0.0, le=1.0, description="Nominal panel conversion efficiency.")
    temperature_coefficient: float = Field(
        -0.0035, description="Fractional efficiency change per degC above reference (typically negative)."
    )
    reference_temperature_c: float = 25.0
    cell_temperature_c: float = 45.0

    # Constant model.
    constant_irradiance_w_m2: float = Field(600.0, ge=0.0)

    # Sinusoidal day/night model.
    peak_irradiance_w_m2: float = Field(1000.0, ge=0.0, description="Solar noon peak irradiance.")
    day_length_hours: float = Field(12.0, gt=0.0, le=24.0)
    sunrise_hour: float = Field(6.0, ge=0.0, lt=24.0)

    # Measured / user-defined profiles.
    irradiance_csv_path: str | None = Field(
        None, description="CSV with columns time_s,irradiance_w_m2 for the 'measured' model."
    )
    user_profile: list[tuple[float, float]] = Field(
        default_factory=list, description="List of (time_s, irradiance_w_m2) breakpoints for the 'user_profile' model."
    )

    cloud: CloudConfig = Field(default_factory=CloudConfig)
    weather_noise: WeatherNoiseConfig = Field(default_factory=WeatherNoiseConfig)

    @model_validator(mode="after")
    def _profile_present_when_selected(self) -> HarvestingConfig:
        if self.model is HarvestModel.MEASURED and not self.irradiance_csv_path:
            raise ValueError("harvesting.model=measured requires irradiance_csv_path")
        if self.model is HarvestModel.USER_PROFILE and len(self.user_profile) < 2:
            raise ValueError("harvesting.model=user_profile requires >= 2 user_profile breakpoints")
        return self


# --------------------------------------------------------------------------
# battery.yaml  (Phase E2)
# --------------------------------------------------------------------------
class SupercapConfig(_StrictModel):
    capacitance_f: float = Field(1.0, gt=0.0, description="Capacitance (F).")
    esr_ohm: float = Field(0.05, ge=0.0, description="Equivalent series resistance (ohm).")
    leakage_current_a: float = Field(5e-6, ge=0.0, description="Self-discharge leakage current (A) at nominal V.")
    max_voltage_v: float = Field(2.7, gt=0.0)
    min_voltage_v: float = Field(0.5, ge=0.0, description="Brown-out cutoff voltage.")
    initial_voltage_v: float = Field(2.0, ge=0.0)

    @model_validator(mode="after")
    def _voltage_ordering(self) -> SupercapConfig:
        if not (self.min_voltage_v <= self.initial_voltage_v <= self.max_voltage_v):
            raise ValueError("supercap voltages must satisfy min <= initial <= max")
        return self


class BatteryCellConfig(_StrictModel):
    capacity_mah: float = Field(100.0, gt=0.0)
    nominal_voltage_v: float = Field(3.7, gt=0.0)
    charge_efficiency: float = Field(0.92, gt=0.0, le=1.0)
    discharge_efficiency: float = Field(0.95, gt=0.0, le=1.0)
    self_discharge_per_day: float = Field(0.02, ge=0.0, le=1.0, description="Fraction of charge lost per day.")
    cutoff_voltage_v: float = Field(3.0, gt=0.0, description="Brown-out cutoff voltage.")
    initial_soc: float = Field(0.6, ge=0.0, le=1.0, description="Initial state of charge (0..1).")


class BatteryConfig(_StrictModel):
    kind: StorageKind = StorageKind.SUPERCAPACITOR
    supercapacitor: SupercapConfig = Field(default_factory=SupercapConfig)
    battery: BatteryCellConfig = Field(default_factory=BatteryCellConfig)


# --------------------------------------------------------------------------
# authentication.yaml  (Phases E5 + E6)
# --------------------------------------------------------------------------
class AuthLevelSpec(_StrictModel):
    """Energy cost and cryptographic strength of one authentication tier."""

    energy_j: float = Field(..., gt=0.0, description="Energy to run this authentication level once (J).")
    ascon_rounds: int = Field(..., gt=0, description="Permutation rounds -- proxy for cryptographic strength.")
    security_weight: float = Field(
        ..., ge=0.0, le=1.0, description="Relative security value 0..1 (MINIMAL -> CRITICAL)."
    )


class AuthPolicyConfig(_StrictModel):
    """Phase E5 -- SoC thresholds that select a default authentication tier."""

    # State-of-charge (0..1) thresholds, highest tier first. A packet is
    # authenticated at the strongest tier whose threshold the current SoC clears.
    critical_soc: float = Field(0.80, ge=0.0, le=1.0)
    high_soc: float = Field(0.60, ge=0.0, le=1.0)
    normal_soc: float = Field(0.40, ge=0.0, le=1.0)
    low_soc: float = Field(0.20, ge=0.0, le=1.0)
    # Below low_soc -> MINIMAL.

    postpone_soc: float = Field(0.10, ge=0.0, le=1.0, description="Below this SoC, defer non-critical packets.")
    harvest_boost_w: float = Field(
        0.02, ge=0.0, description="Harvest rate above which the policy allows one tier stronger than SoC alone."
    )
    priority_floor: dict[str, str] = Field(
        default_factory=lambda: {"high": "normal", "normal": "low", "low": "minimal"},
        description="Minimum auth level guaranteed per packet priority, regardless of SoC.",
    )

    @model_validator(mode="after")
    def _thresholds_descend(self) -> AuthPolicyConfig:
        seq = [self.critical_soc, self.high_soc, self.normal_soc, self.low_soc]
        if any(a < b for a, b in zip(seq, seq[1:])):
            raise ValueError("auth SoC thresholds must be non-increasing: critical >= high >= normal >= low")
        return self


class LyapunovConfig(_StrictModel):
    """Phase E6 -- drift-plus-penalty control parameters."""

    strategy: OptimizerStrategy = OptimizerStrategy.LYAPUNOV
    v_parameter: float = Field(
        50.0, gt=0.0, description="Penalty weight V: larger -> favor authentication quality over energy stability."
    )
    energy_target_soc: float = Field(0.5, ge=0.0, le=1.0, description="SoC the virtual queue stabilizes around.")
    queue_weight: float = Field(1.0, gt=0.0, description="Scales the virtual-queue backlog term.")
    threshold_transmit_soc: float = Field(
        0.15, ge=0.0, le=1.0, description="'threshold' strategy: transmit above this."
    )


class AuthenticationConfig(_StrictModel):
    levels: dict[AuthLevel, AuthLevelSpec] = Field(
        default_factory=lambda: {
            AuthLevel.CRITICAL: AuthLevelSpec(energy_j=1.2e-3, ascon_rounds=12, security_weight=1.0),
            AuthLevel.HIGH: AuthLevelSpec(energy_j=8.0e-4, ascon_rounds=10, security_weight=0.8),
            AuthLevel.NORMAL: AuthLevelSpec(energy_j=5.0e-4, ascon_rounds=8, security_weight=0.6),
            AuthLevel.LOW: AuthLevelSpec(energy_j=3.0e-4, ascon_rounds=6, security_weight=0.4),
            AuthLevel.MINIMAL: AuthLevelSpec(energy_j=1.5e-4, ascon_rounds=4, security_weight=0.2),
        }
    )
    policy: AuthPolicyConfig = Field(default_factory=AuthPolicyConfig)
    optimizer: LyapunovConfig = Field(default_factory=LyapunovConfig)

    @model_validator(mode="after")
    def _all_levels_present(self) -> AuthenticationConfig:
        missing = set(AuthLevel) - set(self.levels)
        if missing:
            raise ValueError(f"authentication.levels is missing tiers: {sorted(m.value for m in missing)}")
        return self


# --------------------------------------------------------------------------
# simulation.yaml  (Phases E3 / E4 / E7)
# --------------------------------------------------------------------------
class OperationCostsConfig(_StrictModel):
    """Phase E3 -- per-operation energy accounting (J), calibratable to INA219 data."""

    mcu_active_w: float = Field(0.033, ge=0.0, description="MCU active power draw (W).")
    mcu_sleep_w: float = Field(1.5e-5, ge=0.0, description="MCU deep-sleep power draw (W).")
    idle_w: float = Field(0.008, ge=0.0, description="Idle (peripherals on, not computing) power draw (W).")
    lora_tx_j: float = Field(0.045, ge=0.0, description="Energy per LoRa transmit (J).")
    lora_rx_j: float = Field(0.012, ge=0.0, description="Energy per LoRa receive window (J).")
    sram_puf_j: float = Field(2.0e-4, ge=0.0, description="Energy per SRAM-PUF read/reconstruction (J).")
    sensor_sample_j: float = Field(5.0e-5, ge=0.0, description="Energy per sensor sample (J).")

    # Nominal per-state durations used by the state machine when it dwells in a state.
    sense_duration_s: float = Field(0.05, gt=0.0)
    authenticate_includes_puf: bool = True


class NodeConfig(_StrictModel):
    """Phase E4 -- node lifecycle timing and duty cycle."""

    sense_interval_s: float = Field(60.0, gt=0.0, description="Nominal time between sensing wake-ups.")
    min_sleep_s: float = Field(1.0, gt=0.0)
    max_sleep_s: float = Field(600.0, gt=0.0)
    boot_energy_j: float = Field(1.0e-3, ge=0.0, description="One-time boot/initialize energy cost (J).")
    brownout_soc: float = Field(0.02, ge=0.0, le=1.0, description="SoC below which the node shuts down.")
    recover_soc: float = Field(0.15, ge=0.0, le=1.0, description="SoC at which a shut-down node reboots.")

    @model_validator(mode="after")
    def _sleep_ordering(self) -> NodeConfig:
        if self.min_sleep_s > self.max_sleep_s:
            raise ValueError("node.min_sleep_s must be <= max_sleep_s")
        return self


class TrafficConfig(_StrictModel):
    """Packet generation feeding the scheduler."""

    packets_per_sense: float = Field(1.0, ge=0.0, description="Mean packets queued per sense event.")
    priority_mix: dict[str, float] = Field(
        default_factory=lambda: {"high": 0.2, "normal": 0.5, "low": 0.3},
        description="Probability mass over packet priorities; auto-normalized.",
    )
    burst_probability: float = Field(0.0, ge=0.0, le=1.0)
    burst_size: int = Field(5, ge=1)

    @field_validator("priority_mix")
    @classmethod
    def _priorities_known(cls, v: dict[str, float]) -> dict[str, float]:
        allowed = {"high", "normal", "low"}
        if set(v) - allowed:
            raise ValueError(f"priority_mix keys must be a subset of {allowed}")
        if sum(v.values()) <= 0:
            raise ValueError("priority_mix must have positive total weight")
        return v


class EnergyDenialConfig(_StrictModel):
    """Phase E8 -- energy-denial attack: forced RX / bogus-auth energy drain."""

    enabled: bool = False
    start_s: float = Field(0.0, ge=0.0)
    duration_s: float = Field(3600.0, ge=0.0)
    forced_rx_per_s: float = Field(2.0, ge=0.0, description="Attacker-induced RX wake-ups per second during attack.")


class SimulationConfig(_StrictModel):
    operations: OperationCostsConfig = Field(default_factory=OperationCostsConfig)
    node: NodeConfig = Field(default_factory=NodeConfig)
    traffic: TrafficConfig = Field(default_factory=TrafficConfig)
    energy_denial: EnergyDenialConfig = Field(default_factory=EnergyDenialConfig)

    num_nodes: int = Field(1, ge=1, le=1000)
    duration_s: float = Field(86400.0, gt=0.0, description="Total simulated time (s).")
    timestep_s: float = Field(1.0, gt=0.0, description="Integration timestep (s).")
    seed: int = 42

    @model_validator(mode="after")
    def _timestep_fits(self) -> SimulationConfig:
        if self.timestep_s > self.duration_s:
            raise ValueError("simulation.timestep_s must be <= duration_s")
        return self


# --------------------------------------------------------------------------
# plots.yaml  (Phase E10)
# --------------------------------------------------------------------------
class PlotsConfig(_StrictModel):
    dpi: int = 300
    formats: list[str] = Field(default_factory=lambda: ["png"])
    style: str = "seaborn-v0_8-whitegrid"
    figure_width_in: float = 8.0
    figure_height_in: float = 5.0

    @field_validator("dpi")
    @classmethod
    def _min_dpi(cls, v: int) -> int:
        if v < 300:
            raise ValueError("dpi must be >= 300 for publication-quality output")
        return v

    @field_validator("formats")
    @classmethod
    def _known_formats(cls, v: list[str]) -> list[str]:
        allowed = {"png", "svg", "pdf"}
        if not v or set(v) - allowed:
            raise ValueError(f"formats must be a non-empty subset of {allowed}")
        return v
