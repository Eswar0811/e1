"""Tests for fog.testbed.reports.ReportGenerator."""

from __future__ import annotations

from pathlib import Path

import openpyxl
import pandas as pd

from fog.testbed.analytics import TestbedAnalytics
from fog.testbed.engine import RunSummary
from fog.testbed.reports import ReportGenerator, _df_to_latex_table, _df_to_markdown_table, _dict_to_markdown_table


def _events() -> list[dict]:
    return [
        dict(
            id=i,
            run_id="r1",
            node_id=(i % 2) + 1,
            packet_kind="normal" if i % 3 else "replay",
            sent_at=float(i),
            arrival_at=float(i) + 0.01,
            delivered=(i % 5 != 0),
            drop_reason=None if i % 5 else "channel_loss",
            corrupted=False,
            duplicate=False,
            out_of_order=False,
            delay_ms=5.0,
            packet_size=64,
            auth_result="AUTH_SUCCESS" if i % 4 else "AUTH_REPLAY",
            auth_reason="",
            ground_truth_attack="replay" if i % 3 == 0 else None,
            energy=100.0 - i,
            latency_ms=float(i % 7),
        )
        for i in range(1, 31)
    ]


def _summary() -> RunSummary:
    return RunSummary(
        run_id="r1",
        scenario="normal_operation",
        node_count=2,
        duration_s=30.0,
        seed=1,
        sent=30,
        delivered=24,
        dropped=6,
        duplicates=0,
        auth_success=20,
        auth_fail=10,
        replay_detected=8,
        wall_clock_s=0.1,
        truncated=False,
    )


def test_markdown_table_helpers_handle_empty_and_nonempty():
    assert "no data" in _df_to_markdown_table(pd.DataFrame())
    df = pd.DataFrame({"a": [1, 2], "b": [1.5, 2.25]})
    rendered = _df_to_markdown_table(df)
    assert "| a | b |" in rendered
    assert "1.5000" in rendered

    assert "none" in _dict_to_markdown_table({})
    assert "| x | 3.1400 |" in _dict_to_markdown_table({"x": 3.14})


def test_latex_table_escapes_special_characters():
    df = pd.DataFrame({"metric": ["a_b & c%"], "value": [1]})
    latex = _df_to_latex_table(df, "My Caption & Stuff", "tab:x")
    assert r"a\_b \& c\%" in latex
    assert r"\caption{My Caption \& Stuff}" in latex
    assert r"\label{tab:x}" in latex


def test_generate_csv_only(tmp_path: Path):
    analytics = TestbedAnalytics(_events())
    paths = ReportGenerator().generate(tmp_path, analytics, _summary(), formats=["csv"])
    assert len(paths.csv) == 2
    for path in paths.csv:
        assert path.exists()
        assert path.read_text().strip() != ""
    assert paths.png == []
    assert paths.pdf is None


def test_generate_all_formats(tmp_path: Path):
    analytics = TestbedAnalytics(_events())
    paths = ReportGenerator().generate(
        tmp_path, analytics, _summary(), formats=["csv", "markdown", "excel", "latex", "png", "pdf"]
    )
    assert len(paths.csv) == 2
    assert len(paths.png) >= 7
    assert paths.markdown is not None and paths.markdown.exists()
    assert paths.latex is not None and paths.latex.exists()
    assert paths.excel is not None and paths.excel.exists()
    assert paths.pdf is not None and paths.pdf.exists()

    markdown_text = paths.markdown.read_text()
    assert "Testbed Report" in markdown_text
    assert "normal_operation" in markdown_text

    workbook = openpyxl.load_workbook(paths.excel)
    assert {"Summary", "PerNode", "Events", "PacketMix"}.issubset(set(workbook.sheetnames))

    assert paths.pdf.stat().st_size > 0
    for png_path in paths.png:
        assert png_path.stat().st_size > 0


def test_generate_empty_analytics_does_not_crash(tmp_path: Path):
    analytics = TestbedAnalytics([])
    summary = RunSummary(
        run_id="r2",
        scenario="normal_operation",
        node_count=1,
        duration_s=1.0,
        seed=None,
        sent=0,
        delivered=0,
        dropped=0,
        duplicates=0,
        auth_success=0,
        auth_fail=0,
        replay_detected=0,
        wall_clock_s=0.0,
        truncated=False,
    )
    paths = ReportGenerator().generate(tmp_path, analytics, summary, formats=["csv", "markdown", "png", "pdf", "latex"])
    assert paths.markdown.exists()
    assert paths.pdf.exists()
    assert "no data" in paths.latex.read_text()


def test_all_paths_helper():
    from fog.testbed.reports import ReportPaths

    paths = ReportPaths(csv=[Path("a.csv")], png=[Path("b.png")], excel=Path("c.xlsx"))
    all_paths = paths.all_paths()
    assert Path("a.csv") in all_paths
    assert Path("b.png") in all_paths
    assert Path("c.xlsx") in all_paths
    assert len(all_paths) == 3
