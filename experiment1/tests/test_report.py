from __future__ import annotations

from pathlib import Path

import pandas as pd

from experiment1.config import Experiment1Config, OutputConfig
from experiment1.report import generate_reports, render_html, render_latex, render_markdown

_SUMMARY = pd.DataFrame(
    [
        {"board": "node01", "ber_mean": 0.057, "mean_inter_hd": 0.501, "key_match_rate": 0.99, "stability": 0.943},
        {"board": "node02", "ber_mean": 0.061, "mean_inter_hd": 0.498, "key_match_rate": 1.00, "stability": 0.939},
    ]
)


def test_render_markdown_contains_header_and_rows() -> None:
    md = render_markdown(_SUMMARY)
    assert "| Board | BER | HD | Key Match | Stability |" in md
    assert "node01" in md
    assert "node02" in md


def test_render_latex_contains_tabular_and_rows() -> None:
    tex = render_latex(_SUMMARY)
    assert r"\begin{tabular}" in tex
    assert "node01" in tex
    assert r"\end{table}" in tex


def test_render_html_contains_table_and_rows() -> None:
    html = render_html(_SUMMARY)
    assert "<table>" in html
    assert "<td>node01</td>" in html


def test_generate_reports_writes_all_three_formats(tmp_path: Path) -> None:
    cfg = Experiment1Config(
        output=OutputConfig(output_dir=str(tmp_path), raw_dir=str(tmp_path / "raw"), plots_dir=str(tmp_path / "plots"))
    )
    paths = generate_reports(cfg, _SUMMARY)
    assert set(paths) == {"md", "tex", "html"}
    for path in paths.values():
        assert path.exists()
        assert path.stat().st_size > 0
