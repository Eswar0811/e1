"""Tests for the pre-Phase-C `fog` CLI commands (run/simulate/stats/plots/export/show-config)."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml
from typer.testing import CliRunner

from fog.app.cli import app

runner = CliRunner(env={"COLUMNS": "200", "TERM": "dumb"})


@pytest.fixture
def cli_config_path(tmp_path: Path) -> Path:
    (tmp_path / "simulation.yaml").write_text(
        yaml.safe_dump({"seed": 1, "num_nodes": 2, "packet_rate_hz": 500.0, "jitter_ms": 0.0, "duration_s": None}),
        encoding="utf-8",
    )
    (tmp_path / "authentication.yaml").write_text(
        yaml.safe_dump({"simulated_keys": {1: "00" * 16, 2: "11" * 16}}), encoding="utf-8"
    )
    (tmp_path / "database.yaml").write_text(
        yaml.safe_dump({"path": str(tmp_path / "fog.db"), "export_dir": str(tmp_path / "exports")}), encoding="utf-8"
    )
    (tmp_path / "logging.yaml").write_text(
        yaml.safe_dump(
            {
                "console_enabled": False,
                "file_path": str(tmp_path / "logs" / "fog.log"),
                "json_path": str(tmp_path / "logs" / "fog.jsonl"),
                "csv_path": str(tmp_path / "logs" / "fog.csv"),
            }
        ),
        encoding="utf-8",
    )
    (tmp_path / "testbed.yaml").write_text(
        yaml.safe_dump({"output_dir": str(tmp_path / "testbed_runs"), "db_path": str(tmp_path / "testbed.db")}),
        encoding="utf-8",
    )
    config_path = tmp_path / "config.yaml"
    config_path.write_text(
        yaml.safe_dump(
            {
                "simulation_config_path": str(tmp_path / "simulation.yaml"),
                "authentication_config_path": str(tmp_path / "authentication.yaml"),
                "database_config_path": str(tmp_path / "database.yaml"),
                "logging_config_path": str(tmp_path / "logging.yaml"),
                "testbed_config_path": str(tmp_path / "testbed.yaml"),
            }
        ),
        encoding="utf-8",
    )
    return config_path


def test_show_config_prints_every_section(cli_config_path: Path):
    result = runner.invoke(app, ["show-config", "--config", str(cli_config_path)])
    assert result.exit_code == 0
    for section in ("app", "simulation", "auth", "database", "logging"):
        assert section in result.stdout


def test_simulate_then_stats_then_plots_then_export(cli_config_path: Path, tmp_path: Path):
    sim_result = runner.invoke(app, ["simulate", "--config", str(cli_config_path), "--duration-s", "0.05"])
    assert sim_result.exit_code == 0, sim_result.stdout
    assert "processed" in sim_result.stdout

    stats_result = runner.invoke(app, ["stats", "--config", str(cli_config_path)])
    assert stats_result.exit_code == 0, stats_result.stdout
    assert "Summary" in stats_result.stdout or "no packets" in stats_result.stdout

    plots_result = runner.invoke(app, ["plots", "--config", str(cli_config_path), "--out-dir", str(tmp_path / "plots")])
    assert plots_result.exit_code == 0, plots_result.stdout

    export_result = runner.invoke(app, ["export", "--config", str(cli_config_path), "--format", "csv"])
    assert export_result.exit_code == 0, export_result.stdout
    assert "exported to" in export_result.stdout


def test_export_bad_format_rejected(cli_config_path: Path):
    runner.invoke(app, ["simulate", "--config", str(cli_config_path), "--duration-s", "0.02"])
    result = runner.invoke(app, ["export", "--config", str(cli_config_path), "--format", "xml"])
    assert result.exit_code != 0


def test_stats_on_empty_database(cli_config_path: Path):
    result = runner.invoke(app, ["stats", "--config", str(cli_config_path)])
    assert result.exit_code == 0
    assert "no packets in database yet" in result.stdout
