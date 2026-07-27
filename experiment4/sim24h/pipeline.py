"""Orchestrates one ``simulate-24h`` run end to end: load Experiment 2
stats -> simulate -> hourly stats -> significance tests -> plots -> tables
-> report. Mirrors :func:`experiment4.analysis_full.run_full_analysis`'s
shape.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

from experiment4.analysis_full import FieldTestResult, write_statistical_tests_md
from experiment4.config import PROJECT_ROOT, Experiment4Config, resolve_path
from experiment4.crypto.experiment2_energy import load_mode_energy, load_mode_timing, load_primitive_stats
from experiment4.sim24h import plots as p
from experiment4.sim24h import tables as t
from experiment4.sim24h.attack_stats import compute_confusion_matrix
from experiment4.sim24h.hourly_stats import compute_hourly_stats
from experiment4.sim24h.report import write_report
from experiment4.sim24h.simulator import run_simulation
from experiment4.sim24h.stats import run_energy_significance_tests

_SUBDIRS = ("plots", "tables", "statistics", "reports", "logs")


@dataclass(slots=True)
class Simulate24hArtifacts:
    output_root: Path
    packet_log_path: Path
    hourly_stats_path: Path
    figure_paths: list[Path] = field(default_factory=list)
    table_paths: list[Path] = field(default_factory=list)
    statistics_path: Path | None = None
    report_path: Path | None = None
    hourly: pd.DataFrame = field(default_factory=pd.DataFrame)
    stat_results: list[FieldTestResult] = field(default_factory=list)


def _make_output_dirs(output_root: Path) -> dict[str, Path]:
    output_root.mkdir(parents=True, exist_ok=True)
    dirs = {name: output_root / name for name in _SUBDIRS}
    for d in dirs.values():
        d.mkdir(parents=True, exist_ok=True)
    return dirs


def _write_all_plots(
    df: pd.DataFrame,
    hourly: pd.DataFrame,
    plots_dir: Path,
    exp4_config: Experiment4Config,
    experiment2_results_dir: Path,
) -> list[Path]:
    publish_config = exp4_config.plots.model_copy(update={"dpi": 300, "formats": ["png", "pdf"]})
    metrics = p.compute_mode_metrics(df)
    primitive_means = {
        name: load_primitive_stats(experiment2_results_dir, name).energy_uj.mean
        for name in ("idle", "puf", "ascon", "ecdh")
    }

    written: list[Path] = []
    written += p.plot_battery_energy_vs_time(df, plots_dir / "battery_energy_vs_time", publish_config)
    written += p.plot_harvested_vs_time(hourly, plots_dir / "harvested_energy_vs_time", publish_config)
    written += p.plot_consumed_vs_time(hourly, plots_dir / "consumed_energy_vs_time", publish_config)
    written += p.plot_energy_balance(hourly, plots_dir / "energy_balance", publish_config)
    written += p.plot_mode_timeline(df, plots_dir / "authentication_mode_timeline", publish_config)
    written += p.plot_hourly_success_rate(hourly, plots_dir / "hourly_success_rate", publish_config)
    written += p.plot_hourly_energy_consumption(hourly, plots_dir / "hourly_energy_consumption", publish_config)
    written += p.plot_mode_utilization_pie(df, plots_dir / "mode_utilization_24h", publish_config)
    written += p.plot_attack_detection_hourly(hourly, plots_dir / "attack_detection_hourly", publish_config)
    written += p.plot_latency_vs_time(df, plots_dir / "latency_vs_time", publish_config)
    written += p.plot_energy_vs_time(df, plots_dir / "energy_vs_time", publish_config)
    written += p.plot_battery_vs_mode(df, plots_dir / "battery_vs_mode", publish_config)
    written += p.plot_security_energy_tradeoff(metrics, plots_dir / "security_vs_energy", publish_config)
    written += p.plot_security_latency_tradeoff(metrics, plots_dir / "security_vs_latency", publish_config)
    written += p.plot_primitive_energy_breakdown(
        primitive_means, plots_dir / "primitive_energy_breakdown", publish_config
    )
    written += p.plot_mode_transitions(df, plots_dir / "mode_transitions", publish_config)
    written += p.plot_battery_percentage(hourly, plots_dir / "battery_percentage", publish_config)
    written += p.plot_packet_timeline(df, plots_dir / "packet_timeline", publish_config)
    written += p.plot_confusion_matrix(df, plots_dir / "confusion_matrix", publish_config)
    written += p.plot_system_overview_timeline(df, hourly, plots_dir / "system_overview_timeline", publish_config)
    return written


def _write_all_tables(df: pd.DataFrame, hourly: pd.DataFrame, tables_dir: Path) -> list[Path]:
    return [
        t.write_table_authentication_summary(df, tables_dir / "table_authentication_summary.csv"),
        t.write_table_energy_summary(df, hourly, tables_dir / "table_energy_summary.csv"),
        t.write_table_mode_time(df, tables_dir / "table_mode_time.csv"),
        t.write_table_attack_summary(df, tables_dir / "table_attack_summary.csv"),
        t.write_table_hourly_summary(hourly, tables_dir / "table_hourly_summary.csv"),
    ]


def run_simulate_24h(
    exp4_config: Experiment4Config,
    *,
    experiment2_results_dir: Path | str = PROJECT_ROOT / "experiment2" / "results",
    output_root: Path | str | None = None,
    max_steps: int | None = None,
    alpha: float = 0.05,
) -> Simulate24hArtifacts:
    """Runs the full ``simulate-24h`` pipeline. ``max_steps`` truncates the
    simulated day (for fast smoke/dev runs); omit it for the real 24h run.
    """
    sim24h_config = exp4_config.sim24h
    experiment2_results_dir = Path(experiment2_results_dir)
    output_root = Path(output_root) if output_root is not None else resolve_path(sim24h_config.output_root)
    dirs = _make_output_dirs(output_root)

    mode_timing_s = load_mode_timing(experiment2_results_dir)
    mode_energy_uj = load_mode_energy(experiment2_results_dir)

    packet_log_path = dirs["logs"] / "packet_log.csv"
    run_simulation(
        exp4_config,
        sim24h_config,
        mode_timing_s,
        mode_energy_uj,
        results_path=packet_log_path,
        max_steps=max_steps,
    )
    df = pd.read_csv(packet_log_path)

    hourly = compute_hourly_stats(df)
    hourly_stats_path = dirs["logs"] / "hourly_stats.csv"
    hourly.to_csv(hourly_stats_path, index=False)

    stat_results = run_energy_significance_tests(df, alpha=alpha)
    statistics_path = write_statistical_tests_md(stat_results, dirs["statistics"] / "statistical_tests.md", alpha=alpha)

    figure_paths = _write_all_plots(df, hourly, dirs["plots"], exp4_config, experiment2_results_dir)
    table_paths = _write_all_tables(df, hourly, dirs["tables"])

    report_path = write_report(
        exp4_config,
        sim24h_config,
        df,
        hourly,
        mode_timing_s,
        mode_energy_uj,
        experiment2_results_dir,
        dirs["reports"] / "simulation24h_report.md",
    )

    return Simulate24hArtifacts(
        output_root=output_root,
        packet_log_path=packet_log_path,
        hourly_stats_path=hourly_stats_path,
        figure_paths=figure_paths,
        table_paths=table_paths,
        statistics_path=statistics_path,
        report_path=report_path,
        hourly=hourly,
        stat_results=stat_results,
    )


__all__ = ["Simulate24hArtifacts", "run_simulate_24h", "compute_confusion_matrix"]
