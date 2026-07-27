"""Tests for the energy-denial resilience evaluation
(experiment4/energy_denial.py) -- real ASCON/ECDH/PUF, real battery/harvest
simulation via experiment4.sim24h.simulator, no mocks. Mirrors
experiment4/tests/test_replay_eval.py's style/fixture shape.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from experiment4 import energy_denial as ed
from experiment4.analysis_full import run_full_analysis
from experiment4.config import load_experiment4_config
from experiment4.crypto.experiment2_energy import load_mode_energy, load_mode_timing


@pytest.fixture
def small_config():
    cfg = load_experiment4_config()
    cfg.run.node_ids = [1]
    cfg.puf.synthetic.memory_size_bytes = 256
    cfg.puf.enrollment.boot_count = 8
    cfg.puf.ecc.secret_length_bits = 64
    return cfg


@pytest.fixture
def mode_timing_and_energy():
    return load_mode_timing("experiment2/results"), load_mode_energy("experiment2/results")


@pytest.fixture
def scenario_logs(small_config, mode_timing_and_energy, tmp_path: Path) -> dict[ed.Scenario, pd.DataFrame]:
    mode_timing_s, mode_energy_uj = mode_timing_and_energy
    return ed.run_all_scenarios(
        small_config, small_config.sim24h, mode_timing_s, mode_energy_uj, output_dir=tmp_path / "logs", max_steps=120
    )


def test_all_three_scenarios_produced(scenario_logs):
    assert set(scenario_logs) == {ed.Scenario.BENIGN, ed.Scenario.FLOOD_NO_BUDGET, ed.Scenario.FLOOD_WITH_BUDGET}
    for df in scenario_logs.values():
        assert len(df) == 120


def test_benign_has_no_attack_packets(scenario_logs):
    benign = scenario_logs[ed.Scenario.BENIGN]
    assert set(benign["AttackType"]) == {"Normal"}


def test_flood_scenarios_have_attack_traffic(scenario_logs):
    for scenario in (ed.Scenario.FLOOD_NO_BUDGET, ed.Scenario.FLOOD_WITH_BUDGET):
        df = scenario_logs[scenario]
        assert set(df["AttackType"]) != {"Normal"}


def test_flood_without_budget_is_pinned_to_full_mode(scenario_logs):
    no_budget = scenario_logs[ed.Scenario.FLOOD_NO_BUDGET]
    assert set(no_budget["Mode"]) == {"FULL"}


def test_adaptive_budget_bounds_drain_under_identical_flood(scenario_logs):
    """The actual scientific claim: same attack rate, but the adaptive
    budget keeps the battery healthier and avoids brownouts that the
    force-FULL scenario suffers."""
    no_budget = scenario_logs[ed.Scenario.FLOOD_NO_BUDGET]
    with_budget = scenario_logs[ed.Scenario.FLOOD_WITH_BUDGET]

    brownouts_no_budget = int((no_budget["Reason"] == "battery_brownout").sum())
    brownouts_with_budget = int((with_budget["Reason"] == "battery_brownout").sum())
    assert brownouts_no_budget > brownouts_with_budget

    min_battery_no_budget = no_budget["BatteryRemaining_pct"].min()
    min_battery_with_budget = with_budget["BatteryRemaining_pct"].min()
    assert min_battery_no_budget < min_battery_with_budget


def test_compute_scenario_summary_shape(scenario_logs):
    summary = ed.compute_scenario_summary(scenario_logs)
    assert len(summary) == 3
    assert set(summary["Scenario"]) == {s.value for s in ed.Scenario}
    for column in ("Packets", "Success Rate (%)", "Min Battery (%)", "Brownouts"):
        assert column in summary.columns


def test_forgery_and_tampering_tables_have_data(scenario_logs, tmp_path: Path):
    flood_with_budget = scenario_logs[ed.Scenario.FLOOD_WITH_BUDGET]
    forgery_path = ed.write_table_forgery_statistics(flood_with_budget, tmp_path / "table_forgery_statistics.csv")
    tampering_path = ed.write_table_tampering_statistics(flood_with_budget, tmp_path / "table_tampering_statistics.csv")

    forgery = pd.read_csv(forgery_path)
    tampering = pd.read_csv(tampering_path)
    for table in (forgery, tampering):
        assert len(table) == 1
        assert table["Packets"].iloc[0] > 0
        assert pd.notna(table["Detection Rate (%)"].iloc[0])
        assert pd.notna(table["Mean Detection Latency (ms)"].iloc[0])
        assert pd.notna(table["Mean Detection Energy (uJ)"].iloc[0])


def test_full_analysis_produces_energy_denial_artifacts_and_report_section(small_config, tmp_path: Path):
    small_config.run.packets_per_mode = 4
    artifacts = run_full_analysis(small_config, output_dir=tmp_path)

    ed_artifacts = artifacts.energy_denial_evaluation
    assert ed_artifacts.table_energy_denial_summary_csv.exists()
    assert ed_artifacts.table_forgery_statistics_csv.exists()
    assert ed_artifacts.table_tampering_statistics_csv.exists()
    assert len(ed_artifacts.plot_paths) == 3 * 2  # png + pdf
    for path in ed_artifacts.plot_paths:
        assert path.exists()

    report_text = artifacts.report_md.read_text(encoding="utf-8")
    assert "## Energy-Denial Resilience Evaluation" in report_text
    assert "#### Benign Results" in report_text
    assert "#### Flood Without Budget" in report_text
    assert "#### Flood With Budget" in report_text
    assert "#### Forgery Statistics" in report_text
    assert "#### Tampering Statistics" in report_text
    assert "### Limitations" in report_text
