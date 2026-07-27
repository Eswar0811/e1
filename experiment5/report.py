"""Experiment 5 -- Markdown / LaTeX / HTML summary report generation.

Reads the ``summary.csv`` table produced by :func:`experiment5.analyzer.run_analysis`
and renders the Voltage/BER/RF-Confidence/Mode table in three formats.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from experiment5.config import Experiment5Config, resolve_path

_HEADERS = ("Voltage", "BER", "RF Confidence", "Mode")


def _table_rows(df: pd.DataFrame) -> list[tuple[str, str, str, str]]:
    rows = []
    for _, row in df.iterrows():
        rows.append(
            (
                f"{row['nominal_voltage_v']:.2f} V",
                f"{row['ber_mean']:.4%}",
                f"{row['rf_confidence_mean']:.4f}",
                str(row["auth_mode"]),
            )
        )
    return rows


def render_markdown(df: pd.DataFrame) -> str:
    lines = [
        "# Experiment 5 -- Anchor Stability vs Supply Voltage",
        "",
        "| " + " | ".join(_HEADERS) + " |",
        "|" + "|".join(["---"] * len(_HEADERS)) + "|",
    ]
    lines += ["| " + " | ".join(row) + " |" for row in _table_rows(df)]
    return "\n".join(lines) + "\n"


def render_latex(df: pd.DataFrame) -> str:
    lines = [
        r"\begin{table}[ht]",
        r"\centering",
        r"\begin{tabular}{lrrr}",
        r"\hline",
        " & ".join(_HEADERS) + r" \\",
        r"\hline",
    ]
    lines += [" & ".join(row) + r" \\" for row in _table_rows(df)]
    lines += [
        r"\hline",
        r"\end{tabular}",
        r"\caption{Anchor stability vs supply voltage (Experiment 5).}",
        r"\end{table}",
    ]
    return "\n".join(lines) + "\n"


def render_html(df: pd.DataFrame) -> str:
    header_html = "".join(f"<th>{h}</th>" for h in _HEADERS)
    rows_html = "\n".join("<tr>" + "".join(f"<td>{cell}</td>" for cell in row) + "</tr>" for row in _table_rows(df))
    return f"<table>\n<thead><tr>{header_html}</tr></thead>\n<tbody>\n{rows_html}\n</tbody>\n</table>\n"


def generate_reports(config: Experiment5Config, summary_df: pd.DataFrame) -> dict[str, Path]:
    """Write ``summary.md``/``summary.tex``/``summary.html`` next to the CSVs."""
    out_dir = resolve_path(Path(config.output.output_dir))
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = {
        "md": out_dir / "summary.md",
        "tex": out_dir / "summary.tex",
        "html": out_dir / "summary.html",
    }
    paths["md"].write_text(render_markdown(summary_df), encoding="utf-8")
    paths["tex"].write_text(render_latex(summary_df), encoding="utf-8")
    paths["html"].write_text(render_html(summary_df), encoding="utf-8")
    return paths
