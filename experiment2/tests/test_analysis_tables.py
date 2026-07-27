from __future__ import annotations

from pathlib import Path

import pandas as pd

from experiment2.analysis import tables
from experiment2.analysis.statistics import compute_all_statistics
from experiment2.raw_capture import load_raw_captures


def _real_captures() -> dict[str, pd.DataFrame]:
    return {
        "idle": load_raw_captures("experiment2/results", "idle"),
        "ascon": load_raw_captures("experiment2/results", "ascon"),
    }


def test_primitive_statistics_table_has_expected_columns_and_rows(tmp_path: Path):
    captures = _real_captures()
    stats = compute_all_statistics(captures)
    out_path = tables.write_primitive_statistics_table(stats, tmp_path / "table_primitive_statistics.csv")

    df = pd.read_csv(out_path)
    assert list(df.columns) == list(tables._TABLE_HEADERS)
    assert len(df) == 2
    assert set(df["Primitive"]) == {"idle", "ascon"}


def test_benchmark_configuration_md_reports_real_sample_counts(tmp_path: Path):
    captures = _real_captures()
    out_path = tables.write_benchmark_configuration_md(captures, tmp_path / "table_benchmark_configuration.md")
    text = out_path.read_text(encoding="utf-8")

    assert "Heltec WiFi LoRa 32 V3" in text
    assert f"idle={len(captures['idle'])}" in text
    assert f"ascon={len(captures['ascon'])}" in text
    # Fields this repo doesn't actually record must say so, not invent a value.
    assert "not recorded" in text


def test_benchmark_configuration_md_handles_empty_captures(tmp_path: Path):
    out_path = tables.write_benchmark_configuration_md({}, tmp_path / "config.md")
    text = out_path.read_text(encoding="utf-8")
    assert "not recorded" in text
