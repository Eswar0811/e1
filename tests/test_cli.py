"""Tests for the ``ehclap-auth`` CLI's config/stats-facing commands.

``run`` and ``dashboard`` aren't exercised here: ``run`` needs a full fog
stack (already covered by ``tests/test_live_receiver.py`` at the library
level) and ``dashboard`` launches a real Streamlit subprocess -- neither is
a CLI-parsing concern.
"""

from __future__ import annotations

from pathlib import Path

from typer.testing import CliRunner

from authentication.decision_logger import DecisionLogger
from receiver.cli import app

runner = CliRunner(env={"COLUMNS": "200", "TERM": "dumb"})


def test_show_config_prints_resolved_config() -> None:
    result = runner.invoke(app, ["show-config"])
    assert result.exit_code == 0
    assert "authentication_mode" in result.output
    assert "confidence_threshold" in result.output


def test_show_config_respects_custom_path(tmp_path: Path) -> None:
    custom = tmp_path / "authentication.yaml"
    custom.write_text("authentication_mode: high_security\n", encoding="utf-8")
    result = runner.invoke(app, ["show-config", "--auth-config", str(custom)])
    assert result.exit_code == 0
    assert "high_security" in result.output


def test_stats_reports_no_decisions_when_csv_missing(tmp_path: Path) -> None:
    custom = tmp_path / "authentication.yaml"
    custom.write_text(f"decisions_csv_path: {tmp_path / 'decisions.csv'}\n", encoding="utf-8")
    result = runner.invoke(app, ["stats", "--auth-config", str(custom)])
    assert result.exit_code == 0
    assert "no decisions logged yet" in result.output


def test_stats_prints_summary_table(tmp_path: Path) -> None:
    csv_path = tmp_path / "decisions.csv"
    logger = DecisionLogger(csv_path)
    logger.log(
        packet_number=1, device_id=1, predicted_node="node1", confidence=0.97, authentication_mode="normal",
        voltage_v=3.7, current_a=0.03, power_w=0.111, authentication_result="ACCEPT", latency_ms=475.2,
    )
    logger.close()

    custom = tmp_path / "authentication.yaml"
    custom.write_text(f"decisions_csv_path: {csv_path}\n", encoding="utf-8")

    result = runner.invoke(app, ["stats", "--auth-config", str(custom)])
    assert result.exit_code == 0
    assert "Authentication Summary" in result.output
    assert "Per-Device" in result.output
