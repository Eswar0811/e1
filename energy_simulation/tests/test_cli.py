from __future__ import annotations

from pathlib import Path

import pytest
from typer.testing import CliRunner

from energy_simulation.app.cli import app

runner = CliRunner()


@pytest.fixture
def cli_config(tmp_path: Path) -> Path:
    """A full set of six YAML config files, sized small/fast for CLI tests."""
    (tmp_path / "harvesting.yaml").write_text(
        "model: constant\nconstant_irradiance_w_m2: 700.0\npanel_area_m2: 0.01\n", encoding="utf-8"
    )
    (tmp_path / "battery.yaml").write_text("kind: supercapacitor\n", encoding="utf-8")
    (tmp_path / "authentication.yaml").write_text("optimizer:\n  strategy: lyapunov\n", encoding="utf-8")
    (tmp_path / "simulation.yaml").write_text(
        "num_nodes: 2\nduration_s: 1800.0\ntimestep_s: 60.0\nseed: 7\n" "node:\n  sense_interval_s: 120.0\n",
        encoding="utf-8",
    )
    (tmp_path / "plots.yaml").write_text(
        "dpi: 300\nformats: [png]\nfigure_width_in: 3.0\nfigure_height_in: 2.0\n", encoding="utf-8"
    )
    config_path = tmp_path / "config.yaml"
    config_path.write_text(
        f"project_name: cli-test\nseed: 7\n"
        f"output_dir: {tmp_path / 'datasets'}\n"
        f"reports_dir: {tmp_path / 'reports'}\n"
        f"harvesting_config_path: {tmp_path / 'harvesting.yaml'}\n"
        f"battery_config_path: {tmp_path / 'battery.yaml'}\n"
        f"authentication_config_path: {tmp_path / 'authentication.yaml'}\n"
        f"simulation_config_path: {tmp_path / 'simulation.yaml'}\n"
        f"plots_config_path: {tmp_path / 'plots.yaml'}\n",
        encoding="utf-8",
    )
    return config_path


def test_show_config(cli_config: Path):
    result = runner.invoke(app, ["show-config", "--config", str(cli_config)])
    assert result.exit_code == 0
    assert "cli-test" in result.stdout


def test_harvest_writes_profile(cli_config: Path, tmp_path: Path):
    result = runner.invoke(app, ["harvest", "--config", str(cli_config), "--timestep-s", "300"])
    assert result.exit_code == 0
    assert (tmp_path / "datasets" / "harvest_profile.csv").exists()


def test_simulate_writes_reports(cli_config: Path, tmp_path: Path):
    result = runner.invoke(app, ["simulate", "--config", str(cli_config), "--name", "t"])
    assert result.exit_code == 0, result.stdout
    assert (tmp_path / "reports" / "t" / "trace.csv").exists()


def test_analyze_reads_trace(cli_config: Path, tmp_path: Path):
    runner.invoke(app, ["simulate", "--config", str(cli_config), "--name", "t"])
    trace = tmp_path / "reports" / "t" / "trace.csv"
    result = runner.invoke(app, ["analyze", str(trace), "--config", str(cli_config)])
    assert result.exit_code == 0


def test_report_generates_figures(cli_config: Path, tmp_path: Path):
    result = runner.invoke(app, ["report", "--config", str(cli_config), "--name", "r"])
    assert result.exit_code == 0, result.stdout
    plots_dir = tmp_path / "reports" / "r" / "plots"
    assert plots_dir.exists()
    assert any(plots_dir.glob("*.png"))


def test_scenario_runs(cli_config: Path, tmp_path: Path):
    result = runner.invoke(app, ["scenario", "night_only", "--config", str(cli_config), "--no-with-plots"])
    assert result.exit_code == 0, result.stdout
    assert (tmp_path / "reports" / "scenario_night_only" / "trace.csv").exists()


def test_scenario_unknown_fails(cli_config: Path):
    result = runner.invoke(app, ["scenario", "nope", "--config", str(cli_config)])
    assert result.exit_code != 0


def test_compare_strategies(cli_config: Path, tmp_path: Path):
    result = runner.invoke(app, ["compare", "--config", str(cli_config), "--name", "cmp"])
    assert result.exit_code == 0, result.stdout
    assert (tmp_path / "reports" / "cmp" / "strategy_comparison.json").exists()
