"""``ehclap-exp4`` command-line entry point (Typer + Rich).

ehclap-exp4 run           # Sender -> Gateway -> Fog -> Gateway -> Sender -> results/experiment4_results.csv
ehclap-exp4 analyze       # per-mode summary stats -> results/experiment4_summary.csv
ehclap-exp4 plots         # the 6 required figures
ehclap-exp4 all           # run -> analyze -> plots, in order
ehclap-exp4 analyze-full  # publication-quality static-run analysis (analyze-full)
ehclap-exp4 simulate-24h  # 24h battery/solar-driven adaptive deployment simulation
ehclap-exp4 validate      # standalone completeness/consistency check -> experiment4_validation.md
ehclap-exp4 show-config   # print the fully resolved configuration
"""

from __future__ import annotations

from pathlib import Path

import typer
from rich.console import Console
from rich.table import Table

from experiment4 import analysis as analysis_mod
from experiment4.analysis_full import run_full_analysis as run_full_analysis_mod
from experiment4.config import load_experiment4_config, resolve_path
from experiment4.plots import save_all_plots
from experiment4.runner import run_experiment
from experiment4.sim24h.pipeline import run_simulate_24h

app = typer.Typer(help="EH-CLAP v3 Experiment 4 -- energy-adaptive authentication CLI", no_args_is_help=True)
console = Console()

_ConfigOpt = typer.Option(None, "--config", "-c", help="Path to configs/experiment4.yaml")


def _summary_path(cfg) -> Path:  # noqa: ANN001
    out_dir = resolve_path(Path(cfg.output.csv_directory))
    return out_dir / cfg.output.summary_filename


def _results_path(cfg) -> Path:  # noqa: ANN001
    out_dir = resolve_path(Path(cfg.output.csv_directory))
    return out_dir / cfg.output.results_filename


@app.command()
def run(config_path: Path | None = _ConfigOpt) -> None:
    """Run Sender -> Gateway -> Fog -> Gateway -> Sender for every mode/node -> experiment4_results.csv."""
    cfg = load_experiment4_config(config_path)
    results_csv = run_experiment(cfg)
    console.print(f"[bold green]done[/] -- wrote {results_csv}")


@app.command()
def analyze(config_path: Path | None = _ConfigOpt) -> None:
    """Per-mode success rate / PDR / latency / energy / FAR / FRR -> experiment4_summary.csv."""
    cfg = load_experiment4_config(config_path)
    summaries = analysis_mod.analyze(_results_path(cfg), _summary_path(cfg))

    table = Table(title="Experiment 4 -- per-mode summary")
    for col in ("mode", "packet_count", "success_rate", "avg_latency_ms", "avg_energy_uj", "false_acceptance_rate"):
        table.add_column(col)
    for s in summaries:
        table.add_row(
            s.mode,
            str(s.packet_count),
            f"{s.success_rate:.2%}",
            f"{s.avg_latency_ms:.4f}",
            f"{s.avg_energy_uj:.2f}",
            f"{s.false_acceptance_rate:.2%}",
        )
    console.print(table)


@app.command()
def plots(config_path: Path | None = _ConfigOpt) -> None:
    """Latency/Energy vs voltage, mode distribution, power per mode, success rate per mode, voltage timeline."""
    import pandas as pd

    cfg = load_experiment4_config(config_path)
    results_df = pd.read_csv(_results_path(cfg))
    summaries = analysis_mod.analyze(_results_path(cfg), _summary_path(cfg))
    summary_df = pd.DataFrame([{f: getattr(s, f) for f in analysis_mod._SUMMARY_FIELDS} for s in summaries])
    written = save_all_plots(cfg, results_df, summary_df)
    for path in written:
        console.print(f"wrote {path}")


@app.command("all")
def run_all(config_path: Path | None = _ConfigOpt) -> None:
    """Run -> analyze -> plots, in order."""
    cfg = load_experiment4_config(config_path)
    run_experiment(cfg)
    summaries = analysis_mod.analyze(_results_path(cfg), _summary_path(cfg))

    import pandas as pd

    results_df = pd.read_csv(_results_path(cfg))
    summary_df = pd.DataFrame([{f: getattr(s, f) for f in analysis_mod._SUMMARY_FIELDS} for s in summaries])
    save_all_plots(cfg, results_df, summary_df)
    console.print(f"[bold green]done[/] -- wrote results under {cfg.output.csv_directory}")


@app.command("analyze-full")
def analyze_full(
    config_path: Path | None = _ConfigOpt,
    experiment2_config_path: Path | None = typer.Option(None, "--experiment2-config", help="Path to configs/experiment2.yaml"),
    experiment2_results_dir: Path | None = typer.Option(None, "--experiment2-results-dir", help="Override the Experiment 2 raw results directory"),
    output_dir: Path | None = typer.Option(None, "--output-dir", help="Override the Experiment 4 output directory"),
) -> None:
    """Publication-quality Experiment 4 analysis that reuses Experiment 2 benchmark statistics."""
    cfg = load_experiment4_config(config_path)
    artifacts = run_full_analysis_mod(
        cfg,
        experiment2_config_path=experiment2_config_path,
        experiment2_results_dir=experiment2_results_dir,
        output_dir=output_dir,
    )
    console.print(f"[bold green]done[/] -- wrote {artifacts.report_md}")
    console.print(f"Experiment 2 statistics: {artifacts.experiment2_artifacts.primitive_statistics_csv}")
    console.print(f"Experiment 4 report: {artifacts.report_md}")


@app.command("simulate-24h")
def simulate_24h(
    config_path: Path | None = _ConfigOpt,
    experiment2_results_dir: Path | None = typer.Option(
        None, "--experiment2-results-dir", help="Override the Experiment 2 raw results directory"
    ),
    output_dir: Path | None = typer.Option(None, "--output-dir", help="Override experiment4/output/24h"),
    resolution_s: int | None = typer.Option(
        None, "--resolution-s", help="Override sim24h.resolution_s (one of 30, 60, 300)"
    ),
    max_packets: int | None = typer.Option(
        None, "--max-packets", help="Dev/debug only: cap the number of simulated steps for a fast run"
    ),
) -> None:
    """24h battery/solar-driven adaptive deployment simulation: real Experiment 2
    primitive costs drive a full day of harvested/consumed energy and
    FULL/NORMAL/LIGHT switching, producing 20 figures, 5 tables, statistical
    tests, and a publication report under experiment4/output/24h/."""
    cfg = load_experiment4_config(config_path)
    if resolution_s is not None:
        cfg.sim24h.resolution_s = resolution_s

    kwargs: dict = {"max_steps": max_packets}
    if experiment2_results_dir is not None:
        kwargs["experiment2_results_dir"] = experiment2_results_dir
    if output_dir is not None:
        kwargs["output_root"] = output_dir

    artifacts = run_simulate_24h(cfg, **kwargs)

    hourly = artifacts.hourly
    total_packets = int(hourly["packets"].sum())
    overall_success = 100.0 * hourly["success"].sum() / total_packets if total_packets else float("nan")
    final_battery = hourly["battery_remaining_pct"].iloc[-1]
    brownouts = int((_read_packet_log(artifacts.packet_log_path)["Reason"] == "battery_brownout").sum())

    table = Table(title="Experiment 4 -- 24h simulation summary")
    for col in ("Packets", "Success %", "Final battery %", "Brownouts", "Figures", "Tables"):
        table.add_column(col)
    table.add_row(
        str(total_packets),
        f"{overall_success:.2f}",
        f"{final_battery:.2f}",
        str(brownouts),
        str(len(artifacts.figure_paths)),
        str(len(artifacts.table_paths)),
    )
    console.print(table)
    console.print(f"[bold green]done[/] -- wrote {artifacts.report_path}")
    console.print(f"Packet log: {artifacts.packet_log_path}")
    console.print(f"Output root: {artifacts.output_root}")


def _read_packet_log(path: Path):  # noqa: ANN202
    import pandas as pd

    return pd.read_csv(path)


@app.command("validate")
def validate(
    config_path: Path | None = _ConfigOpt,
    output_dir: Path | None = typer.Option(
        None, "--output-dir", help="Experiment 4 output dir to validate (default: experiment4/output)"
    ),
    experiment2_results_dir: Path | None = typer.Option(
        None, "--experiment2-results-dir", help="Override the Experiment 2 raw results directory"
    ),
) -> None:
    """Standalone completeness/consistency check over an already-generated
    experiment4/output/ tree (Tasks 6-7): protocol reuse, Experiment 2
    integration, adaptive authentication, replay/forgery/tampering
    evaluation, and report/figure/table completeness. Writes
    experiment4_validation.md and exits non-zero if any check fails."""
    from experiment4.validate import validate_experiment4, write_validation_report

    cfg = load_experiment4_config(config_path)
    root = output_dir if output_dir is not None else Path("experiment4") / "output"
    kwargs: dict = {"exp4_config": cfg}
    if experiment2_results_dir is not None:
        kwargs["experiment2_results_dir"] = experiment2_results_dir

    checks = validate_experiment4(root, **kwargs)
    out_path = write_validation_report(checks, root / "experiment4_validation.md")

    table = Table(title="Experiment 4 -- validation")
    table.add_column("Check")
    table.add_column("Result")
    table.add_column("Detail")
    for check in checks:
        result = "[bold green]PASS[/]" if check.passed else "[bold red]FAIL[/]"
        table.add_row(check.name, result, check.detail)
    console.print(table)
    console.print(f"wrote {out_path}")

    if not all(check.passed for check in checks):
        console.print("[bold red]FAIL[/] -- one or more checks did not pass")
        raise typer.Exit(code=1)
    console.print("[bold green]PASS[/] -- all checks passed")


@app.command("show-config")
def show_config(config_path: Path | None = _ConfigOpt) -> None:
    """Print the fully resolved configuration."""
    cfg = load_experiment4_config(config_path)
    console.print(cfg.model_dump())


if __name__ == "__main__":
    app()
