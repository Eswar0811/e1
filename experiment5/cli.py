"""``ehclap-exp5`` command-line entry point (Typer + Rich).

ehclap-exp5 capture   # voltage-sweep telemetry -> results/raw/<label>.csv
ehclap-exp5 analyze   # RF confidence (experiment3) + PUF BER (experiment1) + thresholds -> results/summary.csv
ehclap-exp5 report    # summary.md / summary.tex / summary.html
ehclap-exp5 plots     # ber/confidence vs voltage, combined, voltage histogram, thresholds, boxplot
ehclap-exp5 all       # every stage above, in order
"""

from __future__ import annotations

from pathlib import Path

import typer
from rich.console import Console
from rich.table import Table

from experiment5 import analyzer as analyzer_mod
from experiment5.capture import VoltageCapture
from experiment5.config import load_experiment5_config
from experiment5.plots import save_all_plots
from experiment5.report import generate_reports
from experiment5.utils import configure_logging, set_global_seed

app = typer.Typer(help="EH-CLAP v3 Experiment 5 -- anchor stability vs supply voltage CLI", no_args_is_help=True)
console = Console()

_ConfigOpt = typer.Option(None, "--config", "-c", help="Path to configs/experiment5.yaml")


@app.command()
def capture(config_path: Path | None = _ConfigOpt) -> None:
    """Run the voltage sweep and write raw telemetry -> results/raw/<label>.csv."""
    configure_logging()
    cfg = load_experiment5_config(config_path)
    set_global_seed(cfg.simulation.seed)

    written = VoltageCapture(cfg).capture_all()
    table = Table(title="Voltage captures")
    table.add_column("voltage")
    table.add_column("count")
    for voltage_v, records in written.items():
        table.add_row(f"{voltage_v:.2f}V", str(len(records)))
    console.print(table)


@app.command()
def analyze(config_path: Path | None = _ConfigOpt) -> None:
    """RF confidence + PUF BER + derived thresholds -> results/summary.csv."""
    configure_logging()
    cfg = load_experiment5_config(config_path)
    _measurements_df, summary_df, thresholds = analyzer_mod.run_analysis(cfg)

    table = Table(title="Per-voltage summary")
    for col in ("voltage_label", "ber_mean", "rf_confidence_mean", "key_match_rate", "auth_mode"):
        table.add_column(col)
    for row in summary_df.itertuples(index=False):
        row_dict = row._asdict()
        table.add_row(
            *(
                f"{row_dict[c]:.4g}" if isinstance(row_dict[c], float) else str(row_dict[c])
                for c in ("voltage_label", "ber_mean", "rf_confidence_mean", "key_match_rate", "auth_mode")
            )
        )
    console.print(table)
    console.print(
        f"thresholds ({thresholds.method}): rf>={thresholds.rf_threshold_normal:.4f} "
        f"ber<={thresholds.ber_threshold_normal:.4%} correction_margin={thresholds.correction_margin:.4f}"
    )


@app.command()
def report(config_path: Path | None = _ConfigOpt) -> None:
    """Generate summary.md / summary.tex / summary.html."""
    configure_logging()
    cfg = load_experiment5_config(config_path)
    _measurements_df, summary_df, _thresholds = analyzer_mod.run_analysis(cfg)
    paths = generate_reports(cfg, summary_df)
    for fmt, path in paths.items():
        console.print(f"wrote {fmt}: {path}")


@app.command()
def plots(config_path: Path | None = _ConfigOpt) -> None:
    """Generate ber_vs_voltage / confidence_vs_voltage / combined_plot / voltage_histogram / thresholds / boxplot."""
    configure_logging()
    cfg = load_experiment5_config(config_path)
    measurements_df, summary_df, thresholds = analyzer_mod.run_analysis(cfg)
    written = save_all_plots(cfg, measurements_df, summary_df, thresholds)
    for path in written:
        console.print(f"wrote {path}")


@app.command("all")
def run_all(config_path: Path | None = _ConfigOpt) -> None:
    """Run capture -> analyze -> report -> plots in order."""
    configure_logging()
    cfg = load_experiment5_config(config_path)
    set_global_seed(cfg.simulation.seed)

    VoltageCapture(cfg).capture_all()
    measurements_df, summary_df, thresholds = analyzer_mod.run_analysis(cfg)
    generate_reports(cfg, summary_df)
    save_all_plots(cfg, measurements_df, summary_df, thresholds)
    console.print(
        f"[bold green]done[/] -- wrote results for {len(cfg.voltages)} voltage level(s) under {cfg.output.output_dir}"
    )


@app.command("show-config")
def show_config(config_path: Path | None = _ConfigOpt) -> None:
    """Print the fully resolved configuration."""
    cfg = load_experiment5_config(config_path)
    console.print(cfg.model_dump())


if __name__ == "__main__":
    app()
