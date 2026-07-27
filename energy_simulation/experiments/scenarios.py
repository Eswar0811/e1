"""Phase E8 -- predefined experiment scenarios.

Each scenario is a pure function that takes the loaded :class:`EnergyConfig`
and returns a *new* config with the relevant sections overridden (pydantic
``model_copy`` keeps the originals immutable). The scenario registry lets the
CLI run any named scenario and auto-generate its reports.

Scenarios exercise the framework across the operating envelope the paper
evaluates: irradiance conditions, storage state, traffic patterns, and the
energy-denial attack.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from energy_simulation.config.loader import EnergyConfig
from energy_simulation.config.schema import HarvestModel, StorageKind


@dataclass(frozen=True, slots=True)
class Scenario:
    name: str
    description: str
    apply: Callable[[EnergyConfig], EnergyConfig]


def _copy(cfg: EnergyConfig, **sections) -> EnergyConfig:
    """Return a new EnergyConfig with the given top-level sections replaced."""
    return EnergyConfig(
        app=sections.get("app", cfg.app),
        harvesting=sections.get("harvesting", cfg.harvesting),
        battery=sections.get("battery", cfg.battery),
        authentication=sections.get("authentication", cfg.authentication),
        simulation=sections.get("simulation", cfg.simulation),
        plots=sections.get("plots", cfg.plots),
    )


def sunny_day(cfg: EnergyConfig) -> EnergyConfig:
    harvesting = cfg.harvesting.model_copy(
        update={
            "model": HarvestModel.SINUSOIDAL,
            "peak_irradiance_w_m2": 1000.0,
            "cloud": cfg.harvesting.cloud.model_copy(update={"enabled": False}),
        }
    )
    return _copy(cfg, harvesting=harvesting)


def cloudy_day(cfg: EnergyConfig) -> EnergyConfig:
    cloud = cfg.harvesting.cloud.model_copy(update={"enabled": True, "attenuation": 0.7, "coverage": 0.8})
    weather = cfg.harvesting.weather_noise.model_copy(update={"enabled": True, "sigma": 0.25, "floor": 0.1})
    harvesting = cfg.harvesting.model_copy(
        update={"model": HarvestModel.SINUSOIDAL, "cloud": cloud, "weather_noise": weather}
    )
    return _copy(cfg, harvesting=harvesting)


def night_only(cfg: EnergyConfig) -> EnergyConfig:
    # A whole simulated night: zero irradiance, so the node runs purely on
    # stored energy -- stresses the low-energy authentication back-off.
    harvesting = cfg.harvesting.model_copy(update={"model": HarvestModel.CONSTANT, "constant_irradiance_w_m2": 0.0})
    return _copy(cfg, harvesting=harvesting)


def low_battery(cfg: EnergyConfig) -> EnergyConfig:
    if cfg.battery.kind is StorageKind.SUPERCAPACITOR:
        supercap = cfg.battery.supercapacitor.model_copy(
            update={"initial_voltage_v": cfg.battery.supercapacitor.min_voltage_v + 0.1}
        )
        battery = cfg.battery.model_copy(update={"supercapacitor": supercap})
    else:
        cell = cfg.battery.battery.model_copy(update={"initial_soc": 0.1})
        battery = cfg.battery.model_copy(update={"battery": cell})
    return _copy(cfg, battery=battery)


def high_harvesting(cfg: EnergyConfig) -> EnergyConfig:
    harvesting = cfg.harvesting.model_copy(update={"model": HarvestModel.CONSTANT, "constant_irradiance_w_m2": 1000.0})
    return _copy(cfg, harvesting=harvesting)


def energy_denial_attack(cfg: EnergyConfig) -> EnergyConfig:
    denial = cfg.simulation.energy_denial.model_copy(
        update={
            "enabled": True,
            "start_s": cfg.simulation.duration_s * 0.25,
            "duration_s": cfg.simulation.duration_s * 0.4,
            "forced_rx_per_s": 3.0,
        }
    )
    simulation = cfg.simulation.model_copy(update={"energy_denial": denial})
    return _copy(cfg, simulation=simulation)


def burst_traffic(cfg: EnergyConfig) -> EnergyConfig:
    traffic = cfg.simulation.traffic.model_copy(update={"burst_probability": 0.2, "burst_size": 10})
    simulation = cfg.simulation.model_copy(update={"traffic": traffic})
    return _copy(cfg, simulation=simulation)


def continuous_sensing(cfg: EnergyConfig) -> EnergyConfig:
    node = cfg.simulation.node.model_copy(update={"sense_interval_s": max(cfg.simulation.timestep_s, 5.0)})
    simulation = cfg.simulation.model_copy(update={"node": node})
    return _copy(cfg, simulation=simulation)


def mixed_workloads(cfg: EnergyConfig) -> EnergyConfig:
    traffic = cfg.simulation.traffic.model_copy(
        update={
            "packets_per_sense": 2.0,
            "burst_probability": 0.1,
            "burst_size": 6,
            "priority_mix": {"high": 0.34, "normal": 0.33, "low": 0.33},
        }
    )
    node = cfg.simulation.node.model_copy(update={"sense_interval_s": 30.0})
    simulation = cfg.simulation.model_copy(update={"traffic": traffic, "node": node})
    return _copy(cfg, simulation=simulation)


SCENARIOS: dict[str, Scenario] = {
    s.name: s
    for s in (
        Scenario("sunny_day", "Clear-sky sinusoidal day, peak 1000 W/m^2.", sunny_day),
        Scenario("cloudy_day", "Heavy cloud attenuation + weather noise.", cloudy_day),
        Scenario("night_only", "Zero irradiance -- runs on stored energy only.", night_only),
        Scenario("low_battery", "Starts near the brown-out floor.", low_battery),
        Scenario("high_harvesting", "Constant strong irradiance (energy surplus).", high_harvesting),
        Scenario("energy_denial", "Attacker forces RX wake-ups to drain the node.", energy_denial_attack),
        Scenario("burst_traffic", "Occasional large packet bursts.", burst_traffic),
        Scenario("continuous_sensing", "Very short sense interval (high duty cycle).", continuous_sensing),
        Scenario("mixed_workloads", "Mixed priorities, bursts, and duty cycle.", mixed_workloads),
    )
}


def get_scenario(name: str) -> Scenario:
    if name not in SCENARIOS:
        raise KeyError(f"unknown scenario {name!r}; choose from {sorted(SCENARIOS)}")
    return SCENARIOS[name]


def apply_scenario(name: str, cfg: EnergyConfig) -> EnergyConfig:
    return get_scenario(name).apply(cfg)
