"""Full ``simulate-24h`` pipeline smoke test at a truncated step count:
asserts every figure/table/report artifact the brief requires actually gets
written, without paying for a full 1440-step run.
"""

from __future__ import annotations

from pathlib import Path

from experiment4.sim24h.pipeline import run_simulate_24h

_EXPECTED_FIGURE_STEMS = 20
_EXPECTED_TABLES = 5


def test_pipeline_writes_all_publication_artifacts(small_config, tmp_path: Path):
    artifacts = run_simulate_24h(small_config, output_root=tmp_path, max_steps=15)

    assert artifacts.packet_log_path.exists()
    assert artifacts.hourly_stats_path.exists()
    assert artifacts.statistics_path is not None and artifacts.statistics_path.exists()
    assert artifacts.report_path is not None and artifacts.report_path.exists()

    # 20 figures x 2 formats (png + pdf).
    assert len(artifacts.figure_paths) == _EXPECTED_FIGURE_STEMS * 2
    for path in artifacts.figure_paths:
        assert path.exists()

    assert len(artifacts.table_paths) == _EXPECTED_TABLES
    for path in artifacts.table_paths:
        assert path.exists()

    for subdir in ("plots", "tables", "statistics", "reports", "logs"):
        assert (tmp_path / subdir).is_dir()

    report_text = artifacts.report_path.read_text(encoding="utf-8")
    assert (
        "All primitive timing, power, and energy values used in the 24-hour simulation "
        "originate directly from Experiment 2 hardware measurements performed on the "
        "Heltec ESP32 platform. No synthetic timing or energy constants were introduced."
    ) in report_text
