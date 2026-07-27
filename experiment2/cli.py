"""``ehclap-energy`` command-line entry point (Typer + Rich).

ehclap-energy benchmark --primitive puf|ascon|ecdh   # one primitive -> results/<primitive>.csv
ehclap-energy benchmark --all                         # idle baseline + every primitive
ehclap-energy analyze                                 # descriptive stats -> results/summary.csv
ehclap-energy report                                  # summary.md / summary.tex / summary.html
ehclap-energy plots                                   # energy_bar / energy_boxplot / current_vs_time / power_vs_time
ehclap-energy analyze-full                            # real-hardware captures -> output/{plots,tables,statistics}/
"""

from __future__ import annotations

from pathlib import Path

import typer
from rich.console import Console
from rich.table import Table

from experiment2 import benchmark as benchmark_mod
from experiment2.analysis.pipeline import run_full_analysis
from experiment2.analyzer import summarize_results_dir, write_summary_csv
from experiment2.config import load_experiment2_config
from experiment2.plots import save_all_plots
from experiment2.report import generate_reports
from experiment2.utils import configure_logging, set_global_seed

app = typer.Typer(help="EH-CLAP v3 Experiment 2 -- per-primitive energy benchmarking CLI", no_args_is_help=True)
console = Console()

_ConfigOpt = typer.Option(None, "--config", "-c", help="Path to configs/experiment2.yaml")


@app.command()
def benchmark(
    config_path: Path | None = _ConfigOpt,
    primitive: str | None = typer.Option(None, "--primitive", help="One of: puf, ascon, ecdh"),
    all_: bool = typer.Option(False, "--all", help="Benchmark the idle baseline + every primitive"),
) -> None:
    """Run the timed benchmark for one primitive (or --all) and write results/*.csv."""
    configure_logging()
    if not all_ and primitive is None:
        raise typer.BadParameter("pass --primitive <puf|ascon|ecdh> or --all")
    cfg = load_experiment2_config(config_path)
    set_global_seed(cfg.seed)

    if all_:
        written = benchmark_mod.run_all(cfg)
    else:
        if primitive not in benchmark_mod.ALL_PRIMITIVES:
            raise typer.BadParameter(f"--primitive must be one of {benchmark_mod.ALL_PRIMITIVES}, got {primitive!r}")
        idle_baseline, idle_records = benchmark_mod.measure_idle_baseline(cfg)
        written = {"idle": benchmark_mod.write_records(idle_records, "idle", cfg)}
        records = benchmark_mod.run_benchmark(primitive, cfg, idle_baseline)
        written[primitive] = benchmark_mod.write_records(records, primitive, cfg)

    table = Table(title="Benchmark results")
    table.add_column("primitive")
    table.add_column("csv path")
    for name, path in written.items():
        table.add_row(name, str(path))
    console.print(table)


@app.command()
def analyze(config_path: Path | None = _ConfigOpt) -> None:
    """Compute descriptive statistics (mean/median/std/min/max/95% CI) -> results/summary.csv."""
    configure_logging()
    cfg = load_experiment2_config(config_path)
    df = summarize_results_dir(cfg)
    out_path = write_summary_csv(cfg)

    columns = ("primitive", "n", "energy_j_mean", "energy_j_std", "duration_s_mean")
    table = Table(title="Per-primitive summary")
    for col in columns:
        table.add_column(col)
    for row in df.itertuples(index=False):
        row_dict = row._asdict()
        table.add_row(*(f"{row_dict[c]:.6g}" if isinstance(row_dict[c], float) else str(row_dict[c]) for c in columns))
    console.print(table)
    console.print(f"wrote {out_path}")


@app.command()
def report(config_path: Path | None = _ConfigOpt) -> None:
    """Generate summary.md / summary.tex / summary.html from results/summary.csv."""
    configure_logging()
    cfg = load_experiment2_config(config_path)
    df = summarize_results_dir(cfg)
    paths = generate_reports(cfg, df)
    for fmt, path in paths.items():
        console.print(f"wrote {fmt}: {path}")


@app.command()
def plots(config_path: Path | None = _ConfigOpt) -> None:
    """Generate energy_bar / energy_boxplot / current_vs_time / power_vs_time."""
    configure_logging()
    cfg = load_experiment2_config(config_path)
    written = save_all_plots(cfg)
    for path in written:
        console.print(f"wrote {path}")


@app.command("analyze-full")
def analyze_full(
    config_path: Path | None = _ConfigOpt,
    results_dir: Path | None = typer.Option(None, "--results-dir", help="Override the real-capture results directory"),
    output_dir: Path | None = typer.Option(None, "--output-dir", help="Override the output directory"),
) -> None:
    """Publication-quality analysis of the REAL per-node hardware captures
    (node*_{idle,puf,ascon,ecdh}.csv): extended statistics, ANOVA/Kruskal-Wallis
    significance tests, tables, and the 12-figure plot suite -> output/{plots,tables,statistics}/.

    Distinct from `analyze`/`report`/`plots` above, which summarize the
    *simulated* benchmark pipeline's clean per-primitive CSVs.
    """
    configure_logging()
    cfg = load_experiment2_config(config_path)
    artifacts = run_full_analysis(cfg, results_dir=results_dir, output_dir=output_dir)

    result_table = Table(title="Experiment 2 -- real hardware capture statistics")
    for col in ("primitive", "n", "latency_mean_s", "energy_mean_j"):
        result_table.add_column(col)
    for s in artifacts.statistics:
        result_table.add_row(
            s.primitive, str(s.n), f"{s.fields['latency'].mean:.6g}", f"{s.fields['energy'].mean:.6g}"
        )
    console.print(result_table)

    console.print(f"wrote {artifacts.primitive_statistics_csv}")
    console.print(f"wrote {artifacts.table_primitive_statistics_csv}")
    console.print(f"wrote {artifacts.table_benchmark_configuration_md}")
    console.print(f"wrote {artifacts.statistical_tests_md}")
    for path in artifacts.plot_paths:
        console.print(f"wrote {path}")


@app.command("show-config")
def show_config(config_path: Path | None = _ConfigOpt) -> None:
    """Print the fully resolved configuration."""
    cfg = load_experiment2_config(config_path)
    console.print(cfg.model_dump())


if __name__ == "__main__":
    app()
