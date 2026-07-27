"""Experiment 1 -- Markdown / LaTeX / HTML summary report generation.

Reads the ``summary.csv`` table produced by :mod:`experiment1.analysis`
and renders the Board/BER/HD/Key-Match/Stability table in three formats.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from experiment1.config import Experiment1Config, resolve_path

_HEADERS = ("Board", "BER", "HD", "Key Match", "Stability")


def _table_rows(df: pd.DataFrame) -> list[tuple[str, str, str, str, str]]:
    rows = []
    for _, row in df.iterrows():
        rows.append(
            (
                str(row["board"]),
                f"{row['ber_mean']:.4%}",
                f"{row['mean_inter_hd']:.4f}",
                f"{row['key_match_rate']:.2%}",
                f"{row['stability']:.4f}",
            )
        )
    return rows


def render_markdown(df: pd.DataFrame) -> str:
    lines = [
        "# Experiment 1 -- SRAM-PUF Characterization Summary",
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
        r"\begin{tabular}{lrrrr}",
        r"\hline",
        " & ".join(_HEADERS) + r" \\",
        r"\hline",
    ]
    lines += [" & ".join(row) + r" \\" for row in _table_rows(df)]
    lines += [
        r"\hline",
        r"\end{tabular}",
        r"\caption{Per-board SRAM-PUF characterization (Experiment 1).}",
        r"\end{table}",
    ]
    return "\n".join(lines) + "\n"


def render_html(df: pd.DataFrame) -> str:
    header_html = "".join(f"<th>{h}</th>" for h in _HEADERS)
    rows_html = "\n".join("<tr>" + "".join(f"<td>{cell}</td>" for cell in row) + "</tr>" for row in _table_rows(df))
    return f"<table>\n<thead><tr>{header_html}</tr></thead>\n<tbody>\n{rows_html}\n</tbody>\n</table>\n"


def generate_reports(config: Experiment1Config, summary_df: pd.DataFrame) -> dict[str, Path]:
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
