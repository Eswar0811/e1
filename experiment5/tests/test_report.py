from __future__ import annotations

from pathlib import Path

import pandas as pd

from experiment5.config import Experiment5Config, OutputConfig
from experiment5.report import generate_reports, render_html, render_latex, render_markdown

_SUMMARY = pd.DataFrame(
    [
        {"nominal_voltage_v": 5.0, "ber_mean": 0.04, "rf_confidence_mean": 0.99, "auth_mode": "FULL"},
        {"nominal_voltage_v": 4.5, "ber_mean": 0.05, "rf_confidence_mean": 0.95, "auth_mode": "NORMAL"},
        {"nominal_voltage_v": 4.0, "ber_mean": 0.07, "rf_confidence_mean": 0.85, "auth_mode": "LIGHT"},
    ]
)


def test_render_markdown_contains_header_and_rows() -> None:
    md = render_markdown(_SUMMARY)
    assert "| Voltage | BER | RF Confidence | Mode |" in md
    assert "FULL" in md
    assert "LIGHT" in md


def test_render_latex_contains_tabular_and_rows() -> None:
    tex = render_latex(_SUMMARY)
    assert r"\begin{tabular}" in tex
    assert "NORMAL" in tex
    assert r"\end{table}" in tex


def test_render_html_contains_table_and_rows() -> None:
    html = render_html(_SUMMARY)
    assert "<table>" in html
    assert "<td>FULL</td>" in html


def test_generate_reports_writes_all_three_formats(tmp_path: Path) -> None:
    cfg = Experiment5Config(
        output=OutputConfig(output_dir=str(tmp_path), raw_dir=str(tmp_path / "raw"), plots_dir=str(tmp_path / "plots"))
    )
    paths = generate_reports(cfg, _SUMMARY)
    assert set(paths) == {"md", "tex", "html"}
    for path in paths.values():
        assert path.exists()
        assert path.stat().st_size > 0
