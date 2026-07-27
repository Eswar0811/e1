"""End-to-end demonstration of the full Phase E pipeline in one script.

Runs a 24-hour, multi-node simulation, prints fleet KPIs, and writes the
trace, metrics, and the complete publication-quality figure suite. Mirrors
``puf_simulation/scripts/full_pipeline_demo.py`` so the two frameworks have a
parallel "does everything work?" entry point.

Usage::

    python -m energy_simulation.scripts.full_pipeline_demo
"""

from __future__ import annotations

from pathlib import Path

from rich.console import Console

from energy_simulation.analytics.export import export_simulation
from energy_simulation.analytics.metrics import AnalyticsEngine
from energy_simulation.config.loader import load_full_config, resolve_path
from energy_simulation.simulator.engine import SimulationEngine
from energy_simulation.visualization.plots import save_all_fleet_plots, save_all_node_plots

console = Console()


def main() -> None:
    cfg = load_full_config()
    cfg.simulation = cfg.simulation.model_copy(update={"num_nodes": 5, "duration_s": 86400.0, "timestep_s": 60.0})

    console.rule("[bold]EH-CLAP v3 -- energy simulation demo")
    result = SimulationEngine(cfg).run(progress=True)

    engine = AnalyticsEngine(result)
    fleet = engine.fleet_metrics()
    for key, value in fleet.items():
        console.print(f"  {key}: {value:.4f}" if isinstance(value, float) else f"  {key}: {value}")

    out_dir = resolve_path(Path(cfg.app.reports_dir)) / "demo"
    export_simulation(result, out_dir)
    df = engine.records_dataframe()
    written = save_all_node_plots(df, 0, out_dir / "plots", cfg.plots)
    written += save_all_fleet_plots(df, engine.node_metrics_dataframe(), out_dir / "plots", cfg.plots)
    console.print(f"[bold green]wrote {len(written)} figures + analytics to {out_dir}[/]")


if __name__ == "__main__":
    main()
