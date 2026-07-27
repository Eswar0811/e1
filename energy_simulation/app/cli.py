"""``energysim`` command-line entry point (Typer + Rich).

energysim harvest    # preview a harvesting profile -> datasets/
energysim simulate    # run the multi-node simulation -> reports/<name>/ (csv/json/sqlite)
energysim analyze      # recompute metrics from a saved trace.csv
energysim report        # full analytics + publication-quality figure suite
energysim scenario       # run a predefined Phase E8 scenario end-to-end
energysim compare         # compare optimizer strategies on the same workload
energysim show-config      # print the fully resolved configuration
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import typer
from rich.console import Console
from rich.table import Table

from energy_simulation.analytics.export import (
    export_csv,
    export_dict_json,
    export_json,
    export_simulation,
)
from energy_simulation.analytics.metrics import AnalyticsEngine
from energy_simulation.config.loader import load_full_config, resolve_path
from energy_simulation.config.schema import OptimizerStrategy
from energy_simulation.experiments.scenarios import SCENARIOS, apply_scenario
from energy_simulation.harvesting.models import create_harvester
from energy_simulation.simulator.engine import SimulationEngine, SimulationResult
from energy_simulation.visualization.plots import save_all_fleet_plots, save_all_node_plots

app = typer.Typer(
    help="EH-CLAP v3 energy-harvesting & adaptive-authentication simulator (Phase E)", no_args_is_help=True
)
console = Console()

_ConfigOpt = typer.Option(None, "--config", "-c", help="Path to energy_simulation/config/config.yaml")


def _override_sim(cfg, seed, duration_s, timestep_s, num_nodes):  # noqa: ANN001
    """Apply CLI overrides onto the simulation config section."""
    updates: dict[str, object] = {}
    if seed is not None:
        updates["seed"] = seed
    if duration_s is not None:
        updates["duration_s"] = duration_s
    if timestep_s is not None:
        updates["timestep_s"] = timestep_s
    if num_nodes is not None:
        updates["num_nodes"] = num_nodes
    return cfg.simulation.model_copy(update=updates) if updates else cfg.simulation


def _reports_dir(cfg, name: str) -> Path:
    return resolve_path(Path(cfg.app.reports_dir)) / name


def _print_fleet(result: SimulationResult) -> None:
    fleet = AnalyticsEngine(result).fleet_metrics()
    table = Table(title="Fleet metrics")
    table.add_column("metric")
    table.add_column("value", justify="right")
    for key, value in fleet.items():
        table.add_row(key, f"{value:.4f}" if isinstance(value, float) else str(value))
    console.print(table)


@app.command()
def harvest(
    config_path: Path | None = _ConfigOpt,
    duration_s: float = typer.Option(86400.0, help="Profile span to preview (s)."),
    timestep_s: float = typer.Option(60.0, help="Sampling interval (s)."),
) -> None:
    """Phase E1: preview the configured harvesting profile and its energy."""
    cfg = load_full_config(config_path)
    import numpy as np

    harvester = create_harvester(cfg.harvesting, np.random.default_rng(cfg.simulation.seed))
    rows = []
    total_j = 0.0
    t = 0.0
    while t < duration_s:
        s = harvester.sample(t, timestep_s)
        total_j += s.energy_j
        rows.append({"t_s": s.t_s, "irradiance_w_m2": s.irradiance_w_m2, "power_w": s.power_w, "energy_j": s.energy_j})
        t += timestep_s

    df = pd.DataFrame(rows)
    out = resolve_path(Path(cfg.app.output_dir)) / "harvest_profile.csv"
    export_csv(df, out)
    console.print(
        f"[bold cyan]{cfg.harvesting.model.value}[/] profile: total={total_j:.3f} J "
        f"peak={df['power_w'].max() * 1000:.2f} mW over {duration_s / 3600:.1f} h"
    )
    console.print(f"  wrote {out}")


@app.command()
def simulate(
    config_path: Path | None = _ConfigOpt,
    seed: int | None = typer.Option(None, help="Override simulation seed (reproducibility)."),
    duration_s: float | None = typer.Option(None, help="Override duration (s)."),
    timestep_s: float | None = typer.Option(None, help="Override timestep (s)."),
    num_nodes: int | None = typer.Option(None, help="Override node count."),
    name: str = typer.Option("default", help="Report subdirectory name."),
) -> None:
    """Phase E7/E9: run the simulation and export the trace + metrics."""
    cfg = load_full_config(config_path)
    cfg.simulation = _override_sim(cfg, seed, duration_s, timestep_s, num_nodes)
    result = SimulationEngine(cfg).run(progress=True)

    out_dir = _reports_dir(cfg, name)
    written = export_simulation(result, out_dir)
    _print_fleet(result)
    for path in written:
        console.print(f"  wrote {path}")


@app.command()
def analyze(
    trace_csv: Path = typer.Argument(..., help="A trace.csv written by `simulate`."),
    config_path: Path | None = _ConfigOpt,
) -> None:
    """Phase E9: recompute per-node + fleet metrics from a saved trace."""
    # config is validated for parity with the other commands, even though the
    # re-analysis reads everything it needs from the trace itself.
    load_full_config(config_path)
    df = pd.read_csv(trace_csv)
    table = Table(title=f"Per-node metrics ({trace_csv})")
    for col in (
        "node_id",
        "harvested_energy_j",
        "consumed_energy_j",
        "packet_delivery_rate",
        "auth_success_rate",
        "mean_soc",
    ):
        table.add_column(col, justify="right")
    for node_id in sorted(df["node_id"].unique()):
        sub = df[df["node_id"] == node_id]
        tx = sub[sub["auth_level"].notna()]
        delivered = int(sub["transmitted"].sum())
        table.add_row(
            str(node_id),
            f"{sub['harvested_energy_j'].sum():.3f}",
            f"{sub['consumed_energy_j'].iloc[-1]:.3f}",
            f"{delivered}",
            f"{tx['auth_success'].mean():.3f}" if len(tx) else "n/a",
            f"{sub['soc'].mean():.3f}",
        )
    console.print(table)
    out = trace_csv.parent / "reanalysis_fleet.json"
    export_dict_json({"rows": len(df), "nodes": int(df["node_id"].nunique())}, out)
    console.print(f"  wrote {out}")


@app.command()
def report(
    config_path: Path | None = _ConfigOpt,
    trace_csv: Path | None = typer.Option(None, help="Reuse a `simulate` trace.csv instead of re-running."),
    name: str = typer.Option("default", help="Report subdirectory name."),
    node: int = typer.Option(0, help="Node id to render single-node figures for."),
) -> None:
    """Phase E9/E10: full statistics + publication-quality figure suite."""
    cfg = load_full_config(config_path)
    plots_dir = _reports_dir(cfg, name) / "plots"

    if trace_csv is not None:
        df = pd.read_csv(trace_csv)
        node_metrics = pd.read_csv(trace_csv.parent / "node_metrics.csv")
    else:
        result = SimulationEngine(cfg).run(progress=True)
        engine = AnalyticsEngine(result)
        df = engine.records_dataframe()
        node_metrics = engine.node_metrics_dataframe()
        export_simulation(result, _reports_dir(cfg, name))

    written = save_all_node_plots(df, node, plots_dir, cfg.plots)
    written += save_all_fleet_plots(df, node_metrics, plots_dir, cfg.plots)
    console.print(f"[bold green]wrote {len(written)} figures to {plots_dir}[/]")
    for path in written:
        console.print(f"  {path}")


@app.command()
def scenario(
    name: str = typer.Argument(..., help=f"One of: {', '.join(sorted(SCENARIOS))}"),
    config_path: Path | None = _ConfigOpt,
    seed: int | None = typer.Option(None, help="Override simulation seed."),
    duration_s: float | None = typer.Option(None, help="Override duration (s)."),
    timestep_s: float | None = typer.Option(None, help="Override timestep (s)."),
    num_nodes: int | None = typer.Option(None, help="Override node count."),
    with_plots: bool = typer.Option(True, help="Also render the figure suite."),
) -> None:
    """Phase E8: run a predefined scenario end-to-end and auto-generate reports."""
    if name not in SCENARIOS:
        raise typer.BadParameter(f"unknown scenario {name!r}; choose from {sorted(SCENARIOS)}")
    cfg = load_full_config(config_path)
    cfg.simulation = _override_sim(cfg, seed, duration_s, timestep_s, num_nodes)
    cfg = apply_scenario(name, cfg)

    console.print(f"[bold]scenario:[/] {name} -- {SCENARIOS[name].description}")
    result = SimulationEngine(cfg).run(progress=True)

    out_dir = _reports_dir(cfg, f"scenario_{name}")
    export_simulation(result, out_dir)
    _print_fleet(result)
    if with_plots:
        engine = AnalyticsEngine(result)
        written = save_all_node_plots(engine.records_dataframe(), 0, out_dir / "plots", cfg.plots)
        written += save_all_fleet_plots(
            engine.records_dataframe(), engine.node_metrics_dataframe(), out_dir / "plots", cfg.plots
        )
        console.print(f"  wrote {len(written)} figures under {out_dir / 'plots'}")


@app.command()
def compare(
    config_path: Path | None = _ConfigOpt,
    duration_s: float | None = typer.Option(None, help="Override duration (s)."),
    timestep_s: float | None = typer.Option(None, help="Override timestep (s)."),
    num_nodes: int | None = typer.Option(None, help="Override node count."),
    name: str = typer.Option("compare", help="Report subdirectory name."),
) -> None:
    """Phase E6: run every optimizer strategy on the same workload and tabulate."""
    cfg = load_full_config(config_path)
    cfg.simulation = _override_sim(cfg, None, duration_s, timestep_s, num_nodes)

    table = Table(title="Optimizer strategy comparison")
    for col in ("strategy", "delivery_rate", "auth_success_rate", "mean_reserve_soc", "brownouts", "mean_utilization"):
        table.add_column(col, justify="right")

    rows = []
    for strategy in OptimizerStrategy:
        optimizer = cfg.authentication.optimizer.model_copy(update={"strategy": strategy})
        auth = cfg.authentication.model_copy(update={"optimizer": optimizer})
        variant = cfg.__class__(
            app=cfg.app,
            harvesting=cfg.harvesting,
            battery=cfg.battery,
            authentication=auth,
            simulation=cfg.simulation,
            plots=cfg.plots,
        )
        result = SimulationEngine(variant).run()
        fleet = AnalyticsEngine(result).fleet_metrics()
        rows.append({"strategy": strategy.value, **fleet})
        table.add_row(
            strategy.value,
            f"{fleet['fleet_packet_delivery_rate']:.3f}",
            f"{fleet['fleet_auth_success_rate']:.3f}",
            f"{fleet['mean_reserve_soc']:.3f}",
            f"{int(fleet['total_brownouts'])}",
            f"{fleet['mean_energy_utilization']:.3f}",
        )
    console.print(table)
    out = _reports_dir(cfg, name) / "strategy_comparison.json"
    export_json(pd.DataFrame(rows), out)
    console.print(f"  wrote {out}")


@app.command("show-config")
def show_config(config_path: Path | None = _ConfigOpt) -> None:
    """Print the fully resolved configuration (all six YAML files merged)."""
    cfg = load_full_config(config_path)
    for label, section in (
        ("app", cfg.app),
        ("harvesting", cfg.harvesting),
        ("battery", cfg.battery),
        ("authentication", cfg.authentication),
        ("simulation", cfg.simulation),
        ("plots", cfg.plots),
    ):
        console.print(f"[bold cyan]{label}[/]")
        console.print(section.model_dump())


if __name__ == "__main__":
    app()
