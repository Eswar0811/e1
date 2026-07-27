"""Experiment 2 -- Markdown / LaTeX / HTML summary report generation.

Reads the ``summary.csv`` table produced by :mod:`experiment2.analyzer` and
renders the same primitive/mean-energy/std-dev/mean-time table in three
formats, so results can be dropped straight into a paper draft (LaTeX), a
GitHub-flavored write-up (Markdown), or a browser (HTML).
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from experiment2.config import Experiment2Config, resolve_path

_HEADERS = ("Primitive", "Mean Energy (J)", "Std Dev Energy (J)", "Mean Time (s)")


def _table_rows(df: pd.DataFrame) -> list[tuple[str, str, str, str]]:
    rows = []
    for _, row in df.iterrows():
        rows.append(
            (
                str(row["primitive"]),
                f"{row['energy_j_mean']:.6e}",
                f"{row['energy_j_std']:.6e}",
                f"{row['duration_s_mean']:.6e}",
            )
        )
    return rows


def render_markdown(df: pd.DataFrame) -> str:
    lines = [
        "# Experiment 2 -- Per-Primitive Energy Summary",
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
        r"\caption{Per-primitive energy consumption (Experiment 2).}",
        r"\end{table}",
    ]
    return "\n".join(lines) + "\n"


def render_html(df: pd.DataFrame) -> str:
    header_html = "".join(f"<th>{h}</th>" for h in _HEADERS)
    rows_html = "\n".join("<tr>" + "".join(f"<td>{cell}</td>" for cell in row) + "</tr>" for row in _table_rows(df))
    return "<table>\n" f"<thead><tr>{header_html}</tr></thead>\n" f"<tbody>\n{rows_html}\n</tbody>\n" "</table>\n"


def generate_reports(config: Experiment2Config, summary_df: pd.DataFrame) -> dict[str, Path]:
    """Write ``summary.md``/``summary.tex``/``summary.html`` next to the CSVs."""
    out_dir = resolve_path(Path(config.output.results_dir))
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
