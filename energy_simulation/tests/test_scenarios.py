from __future__ import annotations

import pytest

from energy_simulation.config.loader import EnergyConfig
from energy_simulation.experiments.scenarios import SCENARIOS, apply_scenario, get_scenario
from energy_simulation.simulator.engine import SimulationEngine


def test_all_scenarios_registered():
    expected = {
        "sunny_day",
        "cloudy_day",
        "night_only",
        "low_battery",
        "high_harvesting",
        "energy_denial",
        "burst_traffic",
        "continuous_sensing",
        "mixed_workloads",
    }
    assert expected <= set(SCENARIOS)


def test_get_unknown_scenario_raises():
    with pytest.raises(KeyError):
        get_scenario("does_not_exist")


def test_night_only_zeroes_irradiance(default_config: EnergyConfig):
    cfg = apply_scenario("night_only", default_config)
    assert cfg.harvesting.constant_irradiance_w_m2 == 0.0


def test_energy_denial_enables_attack(default_config: EnergyConfig):
    cfg = apply_scenario("energy_denial", default_config)
    assert cfg.simulation.energy_denial.enabled is True


def test_cloudy_day_enables_cloud(default_config: EnergyConfig):
    cfg = apply_scenario("cloudy_day", default_config)
    assert cfg.harvesting.cloud.enabled is True


def test_scenario_does_not_mutate_original(default_config: EnergyConfig):
    before = default_config.harvesting.constant_irradiance_w_m2
    apply_scenario("night_only", default_config)
    assert default_config.harvesting.constant_irradiance_w_m2 == before


@pytest.mark.parametrize("name", sorted(SCENARIOS))
def test_every_scenario_runs(name: str, fast_config: EnergyConfig):
    cfg = apply_scenario(name, fast_config)
    result = SimulationEngine(cfg).run()
    assert result.num_nodes == fast_config.simulation.num_nodes
    assert result.timesteps > 0
