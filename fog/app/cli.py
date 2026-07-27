"""``fog`` command-line entry point (Typer + Rich).

fog run              # drive the pipeline from whatever source config.yaml selects
fog simulate          # shortcut: force source=simulation, override rate/duration
fog stats              # summary + per-node table from the database
fog plots               # render all charts to PNG
fog export              # dump the database to CSV/JSON
fog dashboard             # launch the Streamlit dashboard
fog show-config            # print the fully resolved configuration
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import typer
from rich.console import Console
from rich.table import Table

from fog.analytics.statistics import StatisticsEngine
from fog.config.loader import PROJECT_ROOT, load_full_config
from fog.config.schema import SourceType
from fog.core.bootstrap import build_stack
from fog.database.export import export_csv, export_json
from fog.database.repository import PacketRepository
from fog.database.testbed_repository import TestbedRepository
from fog.testbed.analytics import TestbedAnalytics
from fog.testbed.reports import ReportGenerator
from fog.testbed.scenarios import ScenarioRunner, list_scenarios
from fog.visualization.plots import save_all

app = typer.Typer(help="EH-CLAP v3 fog node CLI", no_args_is_help=True)
testbed_app = typer.Typer(help="Multi-node network testbed: scenarios, channel simulation, reports")
app.add_typer(testbed_app, name="testbed")
console = Console()

_ConfigOpt = typer.Option(None, "--config", "-c", help="Path to config.yaml (default: fog/config/config.yaml)")


def _parse_duration(text: str) -> float:
    """Parse a duration like ``30s``, ``5m``, ``2h``, ``1d`` (or a bare number of seconds)."""
    text = text.strip().lower()
    multipliers = {"s": 1.0, "m": 60.0, "h": 3600.0, "d": 86400.0}
    if text and text[-1] in multipliers:
        try:
            return float(text[:-1]) * multipliers[text[-1]]
        except ValueError as exc:
            raise typer.BadParameter(f"invalid duration {text!r}") from exc
    try:
        return float(text)
    except ValueError as exc:
        raise typer.BadParameter(f"invalid duration {text!r}; use e.g. 30s, 5m, 2h, 1d") from exc


@app.command()
def run(
    config_path: Path | None = _ConfigOpt,
    max_packets: int | None = typer.Option(None, help="Stop after N packets (default: run until source is exhausted)"),
) -> None:
    """Drive the full pipeline from whichever source config.yaml selects."""
    cfg = load_full_config(config_path)
    stack = build_stack(cfg)
    console.print(f"[bold cyan]source:[/] {cfg.app.source.type.value}  [bold cyan]db:[/] {cfg.database.path}")
    try:
        processed = stack.processor.run(stack.source, max_packets=max_packets)
    except KeyboardInterrupt:
        console.print("[yellow]interrupted[/]")
        processed = -1
    finally:
        stack.close()
    console.print(f"[bold green]processed {processed if processed >= 0 else 'some'} packets[/]")


@app.command()
def simulate(
    config_path: Path | None = _ConfigOpt,
    duration_s: float | None = typer.Option(None, help="Override simulation.yaml duration_s"),
    packet_rate_hz: float | None = typer.Option(None, help="Override simulation.yaml packet_rate_hz"),
) -> None:
    """Force the simulation source and run it, regardless of config.yaml's source.type."""
    cfg = load_full_config(config_path)
    cfg.app.source.type = SourceType.SIMULATION
    if duration_s is not None:
        cfg.simulation.duration_s = duration_s
    if packet_rate_hz is not None:
        cfg.simulation.packet_rate_hz = packet_rate_hz

    stack = build_stack(cfg)
    console.print(f"[bold cyan]simulating[/] {cfg.simulation.num_nodes} nodes for {cfg.simulation.duration_s}s")
    try:
        processed = stack.processor.run(stack.source)
    except KeyboardInterrupt:
        console.print("[yellow]interrupted[/]")
        processed = -1
    finally:
        stack.close()
    console.print(f"[bold green]processed {processed if processed >= 0 else 'some'} packets[/]")


@app.command()
def stats(config_path: Path | None = _ConfigOpt, limit: int = 5000) -> None:
    """Print a summary + per-node table from the database."""
    cfg = load_full_config(config_path)
    repo = PacketRepository(cfg.database)
    repo.connect()
    engine = StatisticsEngine(repo)
    summary = engine.summary(limit)

    if summary.get("total_packets", 0) == 0:
        console.print("[yellow]no packets in database yet[/]")
        repo.close()
        return

    table = Table(title="Summary")
    table.add_column("Metric")
    table.add_column("Value")
    for key in ("total_packets", "unique_nodes", "success_rate", "avg_rssi", "avg_snr", "avg_latency_ms", "avg_energy"):
        table.add_row(key, str(summary.get(key)))
    console.print(table)

    detection = engine.detection_metrics(limit)
    console.print(
        f"[bold]detection:[/] precision={detection.precision:.3f} recall={detection.recall:.3f} "
        f"f1={detection.f1:.3f} accuracy={detection.accuracy:.3f}"
    )

    per_node = engine.per_node(limit)
    node_table = Table(title="Per-Node")
    for column in per_node.columns:
        node_table.add_column(str(column))
    float_columns = {col for col in per_node.columns if per_node[col].dtype.kind == "f"}
    # itertuples() (unlike iterrows()) keeps each column's own dtype instead of
    # upcasting the whole row to a common type.
    for row in per_node.itertuples(index=False):
        node_table.add_row(
            *(f"{value:.3f}" if col in float_columns else str(value) for col, value in zip(per_node.columns, row))
        )
    console.print(node_table)
    repo.close()


@app.command()
def plots(config_path: Path | None = _ConfigOpt, out_dir: Path = Path("fog/data/plots"), limit: int = 5000) -> None:
    """Render every chart in fog.visualization to PNG files."""
    cfg = load_full_config(config_path)
    repo = PacketRepository(cfg.database)
    repo.connect()
    engine = StatisticsEngine(repo)
    paths = save_all(engine, out_dir, limit)
    repo.close()
    for path in paths:
        console.print(f"wrote {path}")


@app.command()
def export(
    config_path: Path | None = _ConfigOpt,
    fmt: str = typer.Option("csv", "--format", help="csv or json"),
    out: Path | None = None,
) -> None:
    """Export the database to CSV or JSON Lines."""
    cfg = load_full_config(config_path)
    repo = PacketRepository(cfg.database)
    repo.connect()
    if fmt == "csv":
        path = export_csv(repo, out)
    elif fmt == "json":
        path = export_json(repo, out)
    else:
        repo.close()
        raise typer.BadParameter("--format must be 'csv' or 'json'")
    repo.close()
    console.print(f"[bold green]exported to {path}[/]")


@app.command()
def dashboard(config_path: Path | None = _ConfigOpt, port: int = 8501) -> None:
    """Launch the Streamlit dashboard as a subprocess."""
    dashboard_path = PROJECT_ROOT / "fog" / "dashboard" / "streamlit_app.py"
    cmd = [sys.executable, "-m", "streamlit", "run", str(dashboard_path), "--server.port", str(port)]
    console.print(f"[bold cyan]launching[/] {' '.join(cmd)}")
    subprocess.run(cmd, check=False)


@app.command("show-config")
def show_config(config_path: Path | None = _ConfigOpt) -> None:
    """Print the fully resolved configuration (all five YAML files merged)."""
    cfg = load_full_config(config_path)
    for name, section in (
        ("app", cfg.app),
        ("simulation", cfg.simulation),
        ("auth", cfg.auth),
        ("database", cfg.database),
        ("logging", cfg.logging),
    ):
        console.print(f"[bold cyan]{name}[/]")
        console.print(section.model_dump())


@testbed_app.command("list-scenarios")
def testbed_list_scenarios() -> None:
    """List every available Phase C test scenario."""
    table = Table(title="Testbed Scenarios")
    table.add_column("name")
    table.add_column("description")
    for name, description in list_scenarios():
        table.add_row(name, description)
    console.print(table)


@testbed_app.command("run")
def testbed_run(
    scenario: str = typer.Argument(..., help="Scenario name; see `fog testbed list-scenarios`"),
    nodes: int | None = typer.Option(None, "--nodes", "-n", help="Node count override (e.g. 1, 3, 5, 10, 100)"),
    duration: str | None = typer.Option(
        None, "--duration", "-d", help="e.g. 30s, 5m, 2h, 1d (default: scenario's own)"
    ),
    seed: int | None = typer.Option(None, "--seed", help="Override the reproducible RNG seed"),
    formats: str | None = typer.Option(None, "--formats", help="Comma-separated: csv,markdown,excel,latex,png,pdf"),
    max_events: int | None = typer.Option(
        None, "--max-events", help="Safety cap on simulated events; raise for large node_count x duration sweeps"
    ),
    config_path: Path | None = _ConfigOpt,
) -> None:
    """Run one testbed scenario end to end and auto-generate its report."""
    cfg = load_full_config(config_path)
    duration_s = _parse_duration(duration) if duration is not None else None
    format_list = [f.strip() for f in formats.split(",")] if formats else None

    console.print(f"[bold cyan]running[/] scenario={scenario!r} nodes={nodes or cfg.testbed.node_count}")
    result = ScenarioRunner(cfg).run(
        scenario, node_count=nodes, duration_s=duration_s, seed=seed, formats=format_list, max_events=max_events
    )

    summary = result.summary
    console.print(
        f"[bold green]run {result.run_id} finished[/] "
        f"sent={summary.sent} delivered={summary.delivered} dropped={summary.dropped} "
        f"auth_success={summary.auth_success} auth_fail={summary.auth_fail} replay_detected={summary.replay_detected} "
        f"wall_clock_s={summary.wall_clock_s:.2f} truncated={summary.truncated}"
    )
    console.print(
        f"PDR={result.analytics_summary['packet_delivery_ratio']:.3f}  "
        f"auth_success_rate={result.analytics_summary['auth_success_rate']:.3f}  "
        f"detection_f1={result.analytics_summary['detection_f1']:.3f}"
    )
    console.print(f"[bold]reports written to[/] {result.run_dir}")
    for path in result.report_paths.all_paths():
        console.print(f"  {path}")


@testbed_app.command("runs")
def testbed_runs(config_path: Path | None = _ConfigOpt, limit: int = 20) -> None:
    """List past testbed runs from the shared testbed database."""
    cfg = load_full_config(config_path)
    repo = TestbedRepository(cfg.testbed)
    repo.connect()
    rows = repo.fetch_runs(limit)
    repo.close()
    if not rows:
        console.print("[yellow]no testbed runs yet — try `fog testbed run normal_operation`[/]")
        return
    table = Table(title="Testbed Runs")
    for column in ("run_id", "scenario", "node_count", "duration_s", "started_at", "finished_at"):
        table.add_column(column)
    for row in rows:
        table.add_row(
            *(
                str(row.get(col))
                for col in ("run_id", "scenario", "node_count", "duration_s", "started_at", "finished_at")
            )
        )
    console.print(table)


@testbed_app.command("report")
def testbed_report(
    run_id: str,
    config_path: Path | None = _ConfigOpt,
    formats: str | None = typer.Option(None, "--formats", help="Comma-separated: csv,markdown,excel,latex,png,pdf"),
) -> None:
    """Regenerate a run's report from its stored events (no re-simulation)."""
    cfg = load_full_config(config_path)
    repo = TestbedRepository(cfg.testbed)
    repo.connect()
    run_row = repo.fetch_run(run_id)
    if run_row is None:
        repo.close()
        raise typer.BadParameter(f"no such run_id: {run_id}")
    events = repo.fetch_events(run_id)
    repo.close()

    from fog.testbed.engine import RunSummary

    analytics = TestbedAnalytics(events)
    summary_dict = analytics.summary_table()
    run_summary = RunSummary(
        run_id=run_id,
        scenario=run_row["scenario"],
        node_count=run_row["node_count"],
        duration_s=run_row["duration_s"],
        seed=run_row["seed"],
        sent=summary_dict["total_transmissions"],
        delivered=int(analytics.dataframe["delivered"].sum()) if not analytics.is_empty else 0,
        dropped=int((~analytics.dataframe["delivered"]).sum()) if not analytics.is_empty else 0,
        duplicates=int(analytics.dataframe["duplicate"].sum()) if not analytics.is_empty else 0,
        auth_success=int((analytics.dataframe["auth_result"] == "AUTH_SUCCESS").sum()) if not analytics.is_empty else 0,
        auth_fail=int((analytics.dataframe["auth_result"] != "AUTH_SUCCESS").sum()) if not analytics.is_empty else 0,
        replay_detected=(
            int((analytics.dataframe["auth_result"] == "AUTH_REPLAY").sum()) if not analytics.is_empty else 0
        ),
        wall_clock_s=0.0,
        truncated=False,
    )
    format_list = [f.strip() for f in formats.split(",")] if formats else cfg.testbed.report_formats
    run_dir = Path(cfg.testbed.output_dir) / run_id
    paths = ReportGenerator().generate(
        run_dir=run_dir, analytics=analytics, run_summary=run_summary, formats=format_list
    )
    console.print(f"[bold green]regenerated report for {run_id}[/]")
    for path in paths.all_paths():
        console.print(f"  {path}")


if __name__ == "__main__":
    app()
