from __future__ import annotations

from pathlib import Path

import pytest
from typer.testing import CliRunner

from experiment5.cli import app

runner = CliRunner()


@pytest.fixture
def cli_config(tmp_path: Path) -> Path:
    """A small, fast experiment5.yaml -- simulation mode, tiny voltage sweep."""
    config_path = tmp_path / "experiment5.yaml"
    config_path.write_text(
        "voltages: [5.0, 4.5, 4.0]\n"
        "captures_per_voltage: 4\n"
        "simulation:\n"
        "  enabled: true\n"
        "  seed: 13\n"
        "puf:\n"
        "  board: cli-test-anchor\n"
        "  bit_length: 2048\n"
        "output:\n"
        f"  output_dir: {tmp_path / 'results'}\n"
        f"  raw_dir: {tmp_path / 'raw'}\n"
        f"  plots_dir: {tmp_path / 'results' / 'plots'}\n"
        "plots:\n"
        "  dpi: 72\n"
        "  formats: [png]\n",
        encoding="utf-8",
    )
    return config_path


def test_show_config(cli_config: Path) -> None:
    result = runner.invoke(app, ["show-config", "--config", str(cli_config)])
    assert result.exit_code == 0
    assert "cli-test-anchor" in result.output


def test_capture_writes_raw_csvs(cli_config: Path, tmp_path: Path) -> None:
    result = runner.invoke(app, ["capture", "--config", str(cli_config)])
    assert result.exit_code == 0
    assert (tmp_path / "raw" / "V5.00.csv").exists()
    assert (tmp_path / "raw" / "V4.00.csv").exists()


def test_analyze_after_capture(cli_config: Path, tmp_path: Path) -> None:
    runner.invoke(app, ["capture", "--config", str(cli_config)])
    result = runner.invoke(app, ["analyze", "--config", str(cli_config)])
    assert result.exit_code == 0
    assert (tmp_path / "results" / "summary.csv").exists()
    assert (tmp_path / "results" / "thresholds.json").exists()


def test_report_after_capture(cli_config: Path, tmp_path: Path) -> None:
    runner.invoke(app, ["capture", "--config", str(cli_config)])
    result = runner.invoke(app, ["report", "--config", str(cli_config)])
    assert result.exit_code == 0
    assert (tmp_path / "results" / "summary.md").exists()
    assert (tmp_path / "results" / "summary.html").exists()
    assert (tmp_path / "results" / "summary.tex").exists()


def test_plots_after_capture(cli_config: Path, tmp_path: Path) -> None:
    runner.invoke(app, ["capture", "--config", str(cli_config)])
    result = runner.invoke(app, ["plots", "--config", str(cli_config)])
    assert result.exit_code == 0
    assert (tmp_path / "results" / "plots" / "combined_plot.png").exists()


def test_all_command_runs_full_pipeline(cli_config: Path, tmp_path: Path) -> None:
    result = runner.invoke(app, ["all", "--config", str(cli_config)])
    assert result.exit_code == 0
    assert (tmp_path / "raw" / "V5.00.csv").exists()
    assert (tmp_path / "results" / "summary.csv").exists()
    assert (tmp_path / "results" / "summary.md").exists()
    assert (tmp_path / "results" / "plots" / "boxplot.png").exists()
