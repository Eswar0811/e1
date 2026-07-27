"""Report generator (Phase C / C7).

Every scenario run automatically produces CSV, Markdown, LaTeX tables, PNG
charts, an Excel workbook, and a combined PDF summary — no manual step
required. PNG charts and the PDF summary share one set of matplotlib
figures (built once, reused), following the same "functions return a
Figure, never call plt.show()" convention as
:mod:`fog.visualization.plots`. The PDF is assembled with matplotlib's
``PdfPages`` (a title/metrics page plus one page per chart) instead of a
separate PDF-authoring dependency such as reportlab, since the existing
stack already depends on matplotlib for every other chart in this project.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
import pandas as pd
from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.figure import Figure

from fog.testbed.analytics import TestbedAnalytics
from fog.testbed.engine import RunSummary


@dataclass(slots=True)
class ReportPaths:
    """Every artifact :class:`ReportGenerator` wrote for one run."""

    csv: list[Path] = field(default_factory=list)
    excel: Path | None = None
    markdown: Path | None = None
    latex: Path | None = None
    png: list[Path] = field(default_factory=list)
    pdf: Path | None = None

    def all_paths(self) -> list[Path]:
        paths = list(self.csv) + list(self.png)
        for path in (self.excel, self.markdown, self.latex, self.pdf):
            if path is not None:
                paths.append(path)
        return paths


def _df_to_markdown_table(df: pd.DataFrame) -> str:
    """Hand-rolled Markdown table — avoids depending on the optional ``tabulate`` package."""
    if df.empty:
        return "_(no data)_\n"
    headers = [str(c) for c in df.columns]
    lines = ["| " + " | ".join(headers) + " |", "| " + " | ".join(["---"] * len(headers)) + " |"]
    for _, row in df.iterrows():
        cells = [f"{v:.4f}" if isinstance(v, float) else str(v) for v in row]
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines) + "\n"


def _dict_to_markdown_table(data: dict[str, Any]) -> str:
    if not data:
        return "_(none)_\n"
    lines = ["| Metric | Value |", "| --- | --- |"]
    for key, value in data.items():
        rendered = f"{value:.4f}" if isinstance(value, float) else str(value)
        lines.append(f"| {key} | {rendered} |")
    return "\n".join(lines) + "\n"


_LATEX_ESCAPES = {"&": r"\&", "%": r"\%", "$": r"\$", "#": r"\#", "_": r"\_", "{": r"\{", "}": r"\}"}


def _escape_latex(text: str) -> str:
    for char, escaped in _LATEX_ESCAPES.items():
        text = text.replace(char, escaped)
    return text


def _df_to_latex_table(df: pd.DataFrame, caption: str, label: str) -> str:
    if df.empty:
        body = r"\multicolumn{1}{c}{\emph{no data}} \\"
        columns = "l"
    else:
        columns = "l" * len(df.columns)
        header = " & ".join(_escape_latex(str(c)) for c in df.columns) + r" \\"
        rows = []
        for _, row in df.iterrows():
            cells = [f"{v:.4f}" if isinstance(v, float) else _escape_latex(str(v)) for v in row]
            rows.append(" & ".join(cells) + r" \\")
        body = "\n".join([header, r"\hline"] + rows)
    return (
        "\\begin{table}[ht]\n\\centering\n"
        f"\\begin{{tabular}}{{{columns}}}\n\\hline\n{body}\n\\hline\n\\end{{tabular}}\n"
        f"\\caption{{{_escape_latex(caption)}}}\n\\label{{{label}}}\n\\end{{table}}\n"
    )


class ReportGenerator:
    """Builds every requested report artifact for one finished scenario run."""

    def generate(
        self, run_dir: Path, analytics: TestbedAnalytics, run_summary: RunSummary, formats: list[str]
    ) -> ReportPaths:
        run_dir.mkdir(parents=True, exist_ok=True)
        paths = ReportPaths()
        summary = analytics.summary_table()
        figures: dict[str, Figure] = {}

        try:
            if "png" in formats or "pdf" in formats:
                figures = self.build_figures(analytics)
            if "csv" in formats:
                paths.csv = self._write_csv(run_dir, analytics)
            if "png" in formats:
                paths.png = self._write_png(run_dir, figures)
            if "markdown" in formats:
                paths.markdown = self._write_markdown(run_dir, analytics, run_summary, summary)
            if "latex" in formats:
                paths.latex = self._write_latex(run_dir, analytics, summary)
            if "excel" in formats:
                paths.excel = self._write_excel(run_dir, analytics, summary)
            if "pdf" in formats:
                paths.pdf = self._write_pdf(run_dir, run_summary, summary, figures)
        finally:
            for fig in figures.values():
                plt.close(fig)

        return paths

    # ------------------------------------------------------------------ #
    # CSV
    # ------------------------------------------------------------------ #
    def _write_csv(self, run_dir: Path, analytics: TestbedAnalytics) -> list[Path]:
        events_path = run_dir / "events.csv"
        analytics.dataframe.to_csv(events_path, index=False)
        node_path = run_dir / "node_activity.csv"
        analytics.node_activity().to_csv(node_path, index=False)
        return [events_path, node_path]

    # ------------------------------------------------------------------ #
    # Charts (shared by PNG export and the PDF summary)
    # ------------------------------------------------------------------ #
    def build_figures(self, analytics: TestbedAnalytics) -> dict[str, Figure]:
        """Build every chart once — reused for PNG export, the PDF summary, and the dashboard."""
        figures: dict[str, Figure] = {}

        auth_counts = analytics.auth_result_breakdown()
        fig, ax = plt.subplots(figsize=(6, 5))
        if not auth_counts.empty:
            ax.pie(auth_counts.to_numpy(), labels=auth_counts.index, autopct="%1.1f%%")
        ax.set_title("Authentication Result Breakdown")
        figures["auth_result_breakdown"] = fig

        kind_counts = analytics.packet_kind_breakdown()
        fig, ax = plt.subplots(figsize=(7, 5))
        if not kind_counts.empty:
            ax.bar(kind_counts.index.astype(str), kind_counts.to_numpy(), color="#4C72B0")
        ax.set_title("Packet Kind Mix")
        ax.set_ylabel("count")
        ax.tick_params(axis="x", rotation=30)
        fig.tight_layout()
        figures["packet_kind_breakdown"] = fig

        counts, edges = analytics.histogram("latency_ms", bins=20)
        fig, ax = plt.subplots(figsize=(7, 5))
        if len(counts):
            ax.bar(edges[:-1], counts, width=(edges[1] - edges[0]), align="edge", color="#55A868")
        ax.set_title("Processing Latency Histogram")
        ax.set_xlabel("latency (ms)")
        ax.set_ylabel("count")
        figures["latency_histogram"] = fig

        x, y = analytics.cdf("latency_ms")
        fig, ax = plt.subplots(figsize=(7, 5))
        if len(x):
            ax.plot(x, y, color="#C44E52")
        ax.set_title("Processing Latency CDF")
        ax.set_xlabel("latency (ms)")
        ax.set_ylabel("cumulative probability")
        figures["latency_cdf"] = fig

        traffic = analytics.traffic_over_time()
        fig, ax = plt.subplots(figsize=(8, 5))
        if not traffic.empty:
            ax.plot(traffic.index, traffic.to_numpy(), color="#8172B2")
        ax.set_title("Traffic Over Simulated Time")
        ax.set_xlabel("simulated time (s)")
        ax.set_ylabel("packets sent / bucket")
        figures["traffic_over_time"] = fig

        node_df = analytics.node_activity()
        fig, ax = plt.subplots(figsize=(8, 5))
        if not node_df.empty:
            ax.bar(node_df["node_id"].astype(str), node_df["delivery_ratio"], color="#CCB974")
        ax.set_title("Per-Node Packet Delivery Ratio")
        ax.set_xlabel("node_id")
        ax.set_ylabel("delivery ratio")
        ax.set_ylim(0, 1.05)
        figures["node_delivery_ratio"] = fig

        energy_df = analytics.energy_timeline()
        fig, ax = plt.subplots(figsize=(8, 5))
        if not energy_df.empty:
            for node_id, group in energy_df.groupby("node_id"):
                ax.plot(group["sent_at"], group["energy"], label=f"node {node_id}", linewidth=1)
            if energy_df["node_id"].nunique() <= 12:
                ax.legend(fontsize=7)
        ax.set_title("Energy Timeline")
        ax.set_xlabel("simulated time (s)")
        ax.set_ylabel("energy (%)")
        figures["energy_timeline"] = fig

        loss = analytics.packet_loss_by_reason()
        fig, ax = plt.subplots(figsize=(6, 5))
        if not loss.empty:
            ax.bar(loss.index.astype(str), loss.to_numpy(), color="#DA8BC3")
        ax.set_title("Packet Loss by Reason")
        ax.set_ylabel("count")
        figures["packet_loss_by_reason"] = fig

        return figures

    def _write_png(self, run_dir: Path, figures: dict[str, Figure]) -> list[Path]:
        plot_dir = run_dir / "plots"
        plot_dir.mkdir(parents=True, exist_ok=True)
        paths = []
        for name, fig in figures.items():
            path = plot_dir / f"{name}.png"
            fig.savefig(path, dpi=150, bbox_inches="tight")
            paths.append(path)
        return paths

    # ------------------------------------------------------------------ #
    # Markdown
    # ------------------------------------------------------------------ #
    def _write_markdown(
        self, run_dir: Path, analytics: TestbedAnalytics, run_summary: RunSummary, summary: dict[str, Any]
    ) -> Path:
        path = run_dir / "report.md"
        sections = [f"# Testbed Report — {run_summary.scenario} ({run_summary.run_id})", "", "## Run parameters", ""]
        sections.append(
            _dict_to_markdown_table(
                {
                    "scenario": run_summary.scenario,
                    "node_count": run_summary.node_count,
                    "duration_s": run_summary.duration_s,
                    "seed": run_summary.seed,
                    "sent": run_summary.sent,
                    "delivered": run_summary.delivered,
                    "dropped": run_summary.dropped,
                    "wall_clock_s": round(run_summary.wall_clock_s, 3),
                    "truncated": run_summary.truncated,
                }
            )
        )
        sections += ["", "## Summary metrics", ""]
        flat = {k: v for k, v in summary.items() if not isinstance(v, dict)}
        sections.append(_dict_to_markdown_table(flat))
        sections += ["", "## Latency (ms)", ""]
        sections.append(_dict_to_markdown_table(summary["latency_ms"]))
        sections += ["", "## Packet loss by reason", ""]
        sections.append(_dict_to_markdown_table(summary["packet_loss_by_reason"]))
        sections += ["", "## Per-node activity", ""]
        sections.append(_df_to_markdown_table(analytics.node_activity()))
        path.write_text("\n".join(sections), encoding="utf-8")
        return path

    # ------------------------------------------------------------------ #
    # LaTeX
    # ------------------------------------------------------------------ #
    def _write_latex(self, run_dir: Path, analytics: TestbedAnalytics, summary: dict[str, Any]) -> Path:
        path = run_dir / "report.tex"
        flat = {k: v for k, v in summary.items() if not isinstance(v, dict)}
        summary_df = pd.DataFrame({"metric": list(flat.keys()), "value": list(flat.values())})
        content = "\n".join(
            [
                _df_to_latex_table(summary_df, "Run Summary Metrics", "tab:summary"),
                _df_to_latex_table(analytics.node_activity(), "Per-Node Activity", "tab:node-activity"),
            ]
        )
        path.write_text(content, encoding="utf-8")
        return path

    # ------------------------------------------------------------------ #
    # Excel
    # ------------------------------------------------------------------ #
    def _write_excel(self, run_dir: Path, analytics: TestbedAnalytics, summary: dict[str, Any]) -> Path:
        path = run_dir / "report.xlsx"
        flat = {k: v for k, v in summary.items() if not isinstance(v, dict)}
        with pd.ExcelWriter(path, engine="openpyxl") as writer:
            pd.DataFrame({"metric": list(flat.keys()), "value": list(flat.values())}).to_excel(
                writer, sheet_name="Summary", index=False
            )
            analytics.node_activity().to_excel(writer, sheet_name="PerNode", index=False)
            analytics.dataframe.to_excel(writer, sheet_name="Events", index=False)
            pd.Series(summary["packet_kind_breakdown"], dtype="int64", name="count").rename_axis(
                "packet_kind"
            ).reset_index().to_excel(writer, sheet_name="PacketMix", index=False)
        return path

    # ------------------------------------------------------------------ #
    # PDF
    # ------------------------------------------------------------------ #
    def _write_pdf(
        self, run_dir: Path, run_summary: RunSummary, summary: dict[str, Any], figures: dict[str, Figure]
    ) -> Path:
        path = run_dir / "report.pdf"
        with PdfPages(path) as pdf:
            fig, ax = plt.subplots(figsize=(8.27, 11.69))  # A4 portrait
            ax.axis("off")
            lines = [
                "Testbed Report",
                f"Scenario: {run_summary.scenario}",
                f"Run ID: {run_summary.run_id}",
                f"Nodes: {run_summary.node_count}   Duration: {run_summary.duration_s:.1f}s   Seed: {run_summary.seed}",
                "",
            ]
            for key in (
                "total_transmissions",
                "packet_delivery_ratio",
                "auth_success_rate",
                "replay_detection_rate",
                "detection_precision",
                "detection_recall",
                "detection_f1",
                "detection_accuracy",
            ):
                value = summary.get(key)
                rendered = f"{value:.4f}" if isinstance(value, float) else str(value)
                lines.append(f"{key}: {rendered}")
            ax.text(0.03, 0.97, "\n".join(lines), va="top", ha="left", fontsize=11, family="monospace")
            pdf.savefig(fig)
            plt.close(fig)

            for chart_fig in figures.values():
                pdf.savefig(chart_fig)
        return path
