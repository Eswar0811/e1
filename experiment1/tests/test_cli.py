from __future__ import annotations

from pathlib import Path

import pytest
from typer.testing import CliRunner

from experiment1.cli import app

runner = CliRunner()


@pytest.fixture
def cli_config(tmp_path: Path) -> Path:
    """A small, fast experiment1.yaml -- simulation mode, tiny capture counts."""
    config_path = tmp_path / "experiment1.yaml"
    config_path.write_text(
        "boards: [node01, node02]\n"
        "captures_per_board: 8\n"
        "bit_length: 2048\n"
        "majority_threshold: 0.5\n"
        "simulation:\n"
        "  enabled: true\n"
        "  seed: 9\n"
        "ecc:\n"
        "  name: repetition\n"
        "  repetition_factor: 5\n"
        "  secret_length_bits: 16\n"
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
    assert "node01" in result.output


def test_capture_requires_board_or_all(cli_config: Path) -> None:
    result = runner.invoke(app, ["capture", "--config", str(cli_config)])
    assert result.exit_code != 0


def test_capture_single_board(cli_config: Path, tmp_path: Path) -> None:
    result = runner.invoke(app, ["capture", "--config", str(cli_config), "--board", "node01"])
    assert result.exit_code == 0
    assert (tmp_path / "raw" / "node01" / "captures.csv").exists()


def test_capture_rejects_unknown_board(cli_config: Path) -> None:
    result = runner.invoke(app, ["capture", "--config", str(cli_config), "--board", "nodeXX"])
    assert result.exit_code != 0


def test_capture_all_boards(cli_config: Path, tmp_path: Path) -> None:
    result = runner.invoke(app, ["capture", "--config", str(cli_config), "--all"])
    assert result.exit_code == 0
    assert (tmp_path / "raw" / "node01").exists()
    assert (tmp_path / "raw" / "node02").exists()


def test_enroll_after_capture(cli_config: Path, tmp_path: Path) -> None:
    runner.invoke(app, ["capture", "--config", str(cli_config), "--all"])
    result = runner.invoke(app, ["enroll", "--config", str(cli_config), "--all"])
    assert result.exit_code == 0
    assert (tmp_path / "results" / "node01" / "reference.bin").exists()
    assert (tmp_path / "results" / "node02" / "helper_data.json").exists()


def test_reconstruct_after_enroll(cli_config: Path, tmp_path: Path) -> None:
    runner.invoke(app, ["capture", "--config", str(cli_config), "--all"])
    runner.invoke(app, ["enroll", "--config", str(cli_config), "--all"])
    result = runner.invoke(app, ["reconstruct", "--config", str(cli_config), "--all"])
    assert result.exit_code == 0
    assert (tmp_path / "results" / "node01" / "reconstruction.csv").exists()


def test_analyze_end_to_end(cli_config: Path, tmp_path: Path) -> None:
    runner.invoke(app, ["capture", "--config", str(cli_config), "--all"])
    result = runner.invoke(app, ["analyze", "--config", str(cli_config)])
    assert result.exit_code == 0
    assert (tmp_path / "results" / "summary.csv").exists()


def test_report_after_analyze(cli_config: Path, tmp_path: Path) -> None:
    runner.invoke(app, ["capture", "--config", str(cli_config), "--all"])
    result = runner.invoke(app, ["report", "--config", str(cli_config)])
    assert result.exit_code == 0
    assert (tmp_path / "results" / "summary.md").exists()
    assert (tmp_path / "results" / "summary.html").exists()
    assert (tmp_path / "results" / "summary.tex").exists()


def test_plots_after_analyze(cli_config: Path, tmp_path: Path) -> None:
    runner.invoke(app, ["capture", "--config", str(cli_config), "--all"])
    runner.invoke(app, ["analyze", "--config", str(cli_config)])
    result = runner.invoke(app, ["plots", "--config", str(cli_config)])
    assert result.exit_code == 0
    assert (tmp_path / "results" / "plots" / "heatmap.png").exists()


def test_all_command_runs_full_pipeline(cli_config: Path, tmp_path: Path) -> None:
    result = runner.invoke(app, ["all", "--config", str(cli_config)])
    assert result.exit_code == 0
    assert (tmp_path / "results" / "summary.csv").exists()
    assert (tmp_path / "results" / "summary.md").exists()
    assert (tmp_path / "results" / "plots" / "ber_histogram.png").exists()
    assert (tmp_path / "raw" / "node01" / "captures.csv").exists()
