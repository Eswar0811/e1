"""Orchestrates Experiment 2's real-hardware analysis: raw captures ->
statistics -> significance tests -> tables -> the 12-figure plot suite.

Writes everything under ``experiment2/output/{plots,tables,statistics}/``,
per the brief -- distinct from ``experiment2/results/`` (the raw captures
and the *simulated*-pipeline's ``summary.csv``/``summary.md``/plots
directory), so neither pipeline's output overwrites the other's.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from experiment2.analysis import plots as analysis_plots
from experiment2.analysis import stat_tests
from experiment2.analysis import tables
from experiment2.analysis.statistics import PrimitiveStatistics, compute_all_statistics, write_primitive_statistics_csv
from experiment2.config import Experiment2Config, PlotsConfig, resolve_path
from experiment2.raw_capture import RAW_PRIMITIVES, load_all_raw_captures

#: Publication-quality rendering: 300 dpi, PNG + PDF -- overrides
#: ``configs/experiment2.yaml``'s ``plots:`` section (150 dpi/PNG-only,
#: tuned for the simulated pipeline's quick-look figures) for this
#: pipeline specifically. Reuses the same ``PlotsConfig`` pydantic model.
PUBLICATION_PLOTS_CONFIG = PlotsConfig(dpi=300, formats=["png", "pdf"], figure_width_in=8.0, figure_height_in=5.0)


@dataclass(slots=True)
class AnalysisArtifacts:
    captures: dict[str, pd.DataFrame]
    statistics: list[PrimitiveStatistics]
    test_results: list[stat_tests.FieldTestResult]
    primitive_statistics_csv: Path
    table_primitive_statistics_csv: Path
    table_benchmark_configuration_md: Path
    statistical_tests_md: Path
    plot_paths: list[Path]


def run_full_analysis(
    config: Experiment2Config,
    *,
    results_dir: Path | str | None = None,
    output_dir: Path | str | None = None,
    plots_config: PlotsConfig | None = None,
    alpha: float = 0.05,
) -> AnalysisArtifacts:
    """Runs the complete real-hardware analysis pipeline and writes every
    deliverable to disk. Returns the in-memory results too, so callers
    (the CLI, tests) don't need to re-read what was just written.
    """
    results_path = resolve_path(Path(results_dir)) if results_dir is not None else resolve_path(
        Path(config.output.results_dir)
    )
    out_root = resolve_path(Path(output_dir)) if output_dir is not None else resolve_path(Path("experiment2/output"))
    plots_dir = out_root / "plots"
    tables_dir = out_root / "tables"
    statistics_dir = out_root / "statistics"
    plots_cfg = plots_config if plots_config is not None else PUBLICATION_PLOTS_CONFIG

    captures = load_all_raw_captures(results_path, RAW_PRIMITIVES)
    if not captures:
        raise FileNotFoundError(f"no real per-primitive captures found under {results_path}/node*_<primitive>.csv")

    stats = compute_all_statistics(captures, config.confidence_level)
    test_results = stat_tests.run_all_tests(captures, alpha)

    primitive_statistics_csv = write_primitive_statistics_csv(stats, statistics_dir / "primitive_statistics.csv")
    table_primitive_statistics_csv = tables.write_primitive_statistics_table(
        stats, tables_dir / "table_primitive_statistics.csv"
    )
    table_benchmark_configuration_md = tables.write_benchmark_configuration_md(
        captures, tables_dir / "table_benchmark_configuration.md"
    )
    statistical_tests_md = stat_tests.write_statistical_tests_md(
        test_results, statistics_dir / "statistical_tests.md", alpha
    )
    plot_paths = analysis_plots.save_all_plots(captures, stats, plots_dir, plots_cfg)

    return AnalysisArtifacts(
        captures=captures,
        statistics=stats,
        test_results=test_results,
        primitive_statistics_csv=primitive_statistics_csv,
        table_primitive_statistics_csv=table_primitive_statistics_csv,
        table_benchmark_configuration_md=table_benchmark_configuration_md,
        statistical_tests_md=statistical_tests_md,
        plot_paths=plot_paths,
    )
