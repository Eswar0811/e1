"""Tests for the Experiment 4 validation harness (experiment4/validate.py)."""

from __future__ import annotations

from pathlib import Path

import pytest

from experiment4.analysis_full import run_full_analysis
from experiment4.config import load_experiment4_config
from experiment4.validate import validate_experiment4, write_validation_report


@pytest.fixture
def small_config():
    cfg = load_experiment4_config()
    cfg.run.node_ids = [1]
    cfg.puf.synthetic.memory_size_bytes = 256
    cfg.puf.enrollment.boot_count = 8
    cfg.puf.ecc.secret_length_bits = 64
    return cfg


@pytest.fixture
def full_run_output(small_config, tmp_path: Path) -> Path:
    small_config.run.packets_per_mode = 4
    run_full_analysis(small_config, output_dir=tmp_path)
    return tmp_path


def test_validate_passes_all_checks_on_a_complete_run(small_config, full_run_output: Path):
    checks = validate_experiment4(full_run_output, exp4_config=small_config)
    assert len(checks) == 9
    failing = [c.name for c in checks if not c.passed]
    assert failing == [], f"unexpected failures: {failing}"


def test_write_validation_report_includes_overall_pass(small_config, full_run_output: Path):
    checks = validate_experiment4(full_run_output, exp4_config=small_config)
    out_path = write_validation_report(checks, full_run_output / "experiment4_validation.md")
    text = out_path.read_text(encoding="utf-8")
    assert "## Overall: PASS" in text
    for check in checks:
        assert check.name in text


def test_validate_fails_when_a_table_is_missing(small_config, full_run_output: Path):
    (full_run_output / "tables" / "table_forgery_statistics.csv").unlink()
    checks = validate_experiment4(full_run_output, exp4_config=small_config)
    by_name = {c.name: c for c in checks}
    assert by_name["forgery evaluation"].passed is False
    assert by_name["table completeness"].passed is False
    assert any(not c.passed for c in checks)


def test_validate_fails_when_report_is_missing(small_config, full_run_output: Path):
    (full_run_output / "report" / "experiment4_report.md").unlink()
    checks = validate_experiment4(full_run_output, exp4_config=small_config)
    by_name = {c.name: c for c in checks}
    assert by_name["report completeness"].passed is False


def test_validate_on_empty_output_dir_fails_everything_except_the_live_checks(small_config, tmp_path: Path):
    # protocol reuse and experiment 2 integration are live checks that don't
    # depend on any generated output existing.
    checks = validate_experiment4(tmp_path, exp4_config=small_config)
    by_name = {c.name: c for c in checks}
    assert by_name["protocol reuse"].passed is True
    assert by_name["experiment 2 integration"].passed is True
    assert by_name["adaptive authentication"].passed is False
    assert by_name["report completeness"].passed is False
    assert by_name["figure completeness"].passed is False
    assert by_name["table completeness"].passed is False
