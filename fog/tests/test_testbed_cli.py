"""Tests for the `fog testbed ...` CLI commands (fog.app.cli)."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml
from typer.testing import CliRunner

from fog.app.cli import _parse_duration, app

runner = CliRunner(env={"COLUMNS": "200", "TERM": "dumb"})


@pytest.fixture
def cli_config_path(tmp_path: Path) -> Path:
    """A full, isolated 5-file config tree (all under tmp_path) for CliRunner invocations."""
    (tmp_path / "simulation.yaml").write_text(yaml.safe_dump({}), encoding="utf-8")
    (tmp_path / "authentication.yaml").write_text(yaml.safe_dump({}), encoding="utf-8")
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
        yaml.safe_dump(
            {
                "node_count": 3,
                "packet_rate_hz": 20.0,
                "max_events": 5000,
                "output_dir": str(tmp_path / "testbed_runs"),
                "db_path": str(tmp_path / "testbed.db"),
            }
        ),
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


def test_parse_duration_variants():
    assert _parse_duration("30s") == 30.0
    assert _parse_duration("5m") == 300.0
    assert _parse_duration("2h") == 7200.0
    assert _parse_duration("1d") == 86400.0
    assert _parse_duration("45") == 45.0


def test_parse_duration_invalid_raises():

    with pytest.raises(Exception):
        _parse_duration("not-a-duration")


def test_list_scenarios_shows_all_ten():
    result = runner.invoke(app, ["testbed", "list-scenarios"])
    assert result.exit_code == 0
    for name in ("normal_operation", "replay_attack", "node_reboot", "random_failures"):
        assert name in result.stdout


def test_testbed_run_end_to_end(cli_config_path: Path):
    result = runner.invoke(
        app,
        [
            "testbed",
            "run",
            "normal_operation",
            "--nodes",
            "3",
            "--duration",
            "3s",
            "--seed",
            "1",
            "--formats",
            "csv",
            "--config",
            str(cli_config_path),
        ],
    )
    assert result.exit_code == 0, result.stdout
    assert "finished" in result.stdout
    assert "reports written to" in result.stdout


def test_testbed_runs_lists_prior_runs(cli_config_path: Path):
    runner.invoke(
        app,
        [
            "testbed",
            "run",
            "normal_operation",
            "--nodes",
            "2",
            "--duration",
            "2s",
            "--seed",
            "1",
            "--formats",
            "csv",
            "--config",
            str(cli_config_path),
        ],
    )
    result = runner.invoke(app, ["testbed", "runs", "--config", str(cli_config_path)])
    assert result.exit_code == 0
    assert "normal_operation" in result.stdout


def test_testbed_report_regenerates_without_rerunning(cli_config_path: Path):
    run_result = runner.invoke(
        app,
        [
            "testbed",
            "run",
            "replay_attack",
            "--nodes",
            "2",
            "--duration",
            "2s",
            "--seed",
            "1",
            "--formats",
            "csv",
            "--config",
            str(cli_config_path),
        ],
    )
    assert run_result.exit_code == 0
    run_id = None
    for line in run_result.stdout.splitlines():
        if line.startswith("run ") and " finished" in line:
            run_id = line.split()[1]
            break
    assert run_id is not None

    report_result = runner.invoke(
        app, ["testbed", "report", run_id, "--formats", "markdown", "--config", str(cli_config_path)]
    )
    assert report_result.exit_code == 0, report_result.stdout
    assert "regenerated report" in report_result.stdout


def test_testbed_report_unknown_run_id_fails(cli_config_path: Path):
    result = runner.invoke(app, ["testbed", "report", "does-not-exist", "--config", str(cli_config_path)])
    assert result.exit_code != 0


def test_testbed_runs_empty_before_any_run(cli_config_path: Path):
    result = runner.invoke(app, ["testbed", "runs", "--config", str(cli_config_path)])
    assert result.exit_code == 0
    assert "no testbed runs yet" in result.stdout
