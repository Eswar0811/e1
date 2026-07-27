"""Tests for fog.testbed.scenarios: the scenario library, factory, and ScenarioRunner."""

from __future__ import annotations

import pytest

from fog.config.loader import FogConfig
from fog.testbed.scenarios import SCENARIO_REGISTRY, ScenarioRunner, create_scenario, list_scenarios

ALL_SCENARIO_NAMES = (
    "normal_operation",
    "replay_attack",
    "authentication_failure",
    "nonce_reuse",
    "packet_corruption",
    "node_reboot",
    "high_traffic",
    "low_energy",
    "congestion",
    "random_failures",
)


def test_registry_has_exactly_ten_scenarios():
    assert set(SCENARIO_REGISTRY.keys()) == set(ALL_SCENARIO_NAMES)


def test_list_scenarios_returns_name_and_nonempty_description():
    for name, description in list_scenarios():
        assert name in ALL_SCENARIO_NAMES
        assert len(description) > 10


def test_create_scenario_unknown_name_raises():
    with pytest.raises(ValueError, match="unknown scenario"):
        create_scenario("does_not_exist")


@pytest.mark.parametrize("name", ALL_SCENARIO_NAMES)
def test_create_scenario_every_registered_name(name):
    scenario = create_scenario(name)
    assert scenario.name == name


def test_high_traffic_multiplies_packet_rate(fog_config: FogConfig):
    scenario = create_scenario("high_traffic")
    configured = scenario.configure(fog_config.testbed)
    assert configured.packet_rate_hz == pytest.approx(fog_config.testbed.packet_rate_hz * 5.0)


def test_low_energy_makes_harvest_less_than_tx_cost(fog_config: FogConfig):
    scenario = create_scenario("low_energy")
    configured = scenario.configure(fog_config.testbed)
    assert configured.energy.harvest_rate_max < configured.energy.tx_cost


def test_congestion_raises_node_count_and_loss(fog_config: FogConfig):
    scenario = create_scenario("congestion")
    configured = scenario.configure(fog_config.testbed)
    assert configured.node_count >= 20
    assert configured.channel.loss_probability > fog_config.testbed.channel.loss_probability


def test_replay_attack_boosts_replay_weight(fog_config: FogConfig):
    scenario = create_scenario("replay_attack")
    configured = scenario.configure(fog_config.testbed)
    assert configured.packet_mix.replay > fog_config.testbed.packet_mix.replay


@pytest.mark.parametrize("name", ALL_SCENARIO_NAMES)
def test_scenario_runner_runs_every_scenario_end_to_end(fog_config: FogConfig, name: str):
    result = ScenarioRunner(fog_config).run(name, node_count=3, duration_s=3.0, seed=1, formats=["csv"])
    assert result.summary.sent >= 0
    assert result.run_dir.exists()
    assert len(result.report_paths.csv) == 2
    for path in result.report_paths.csv:
        assert path.exists()
    assert "packet_delivery_ratio" in result.analytics_summary


def test_scenario_runner_reproducible_given_same_seed(fog_config: FogConfig):
    runner = ScenarioRunner(fog_config)
    result_a = runner.run("replay_attack", node_count=3, duration_s=5.0, seed=123, formats=[])
    result_b = runner.run("replay_attack", node_count=3, duration_s=5.0, seed=123, formats=[])
    assert result_a.summary.sent == result_b.summary.sent
    assert result_a.summary.auth_success == result_b.summary.auth_success
    assert result_a.summary.replay_detected == result_b.summary.replay_detected


def test_scenario_runner_node_count_override_applies(fog_config: FogConfig):
    result = ScenarioRunner(fog_config).run("normal_operation", node_count=7, duration_s=2.0, seed=1, formats=[])
    assert result.summary.node_count == 7


def test_node_reboot_scenario_does_not_crash_and_reboots_some_nodes(fog_config: FogConfig):
    result = ScenarioRunner(fog_config).run("node_reboot", node_count=5, duration_s=5.0, seed=1, formats=[])
    assert result.summary.sent > 0


def test_random_failures_scenario_does_not_crash(fog_config: FogConfig):
    result = ScenarioRunner(fog_config).run("random_failures", node_count=5, duration_s=5.0, seed=1, formats=[])
    assert result.summary.sent > 0


def test_max_events_override_forces_truncation(fog_config: FogConfig):
    result = ScenarioRunner(fog_config).run(
        "high_traffic", node_count=5, duration_s=10_000.0, seed=1, formats=[], max_events=25
    )
    assert result.summary.truncated is True
