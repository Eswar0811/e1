"""``ehclap-auth`` command-line entry point (Typer + Rich), mirroring
``fog.app.cli``'s conventions for the Phase H RF-authentication layer.

ehclap-auth run           # drive LiveReceiver from whatever fog/authentication configs select
ehclap-auth stats         # summary + per-device table from the decision log
ehclap-auth dashboard     # launch the Streamlit dashboard
ehclap-auth show-config   # print the fully resolved authentication config
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import typer
from rich.console import Console
from rich.table import Table

from authentication.config import DEFAULT_CONFIG_PATH, load_authentication_config
from authentication.statistics import AuthenticationStatistics
from fog.config.loader import DEFAULT_APP_CONFIG_PATH, load_full_config
from receiver.live_receiver import LiveReceiver

app = typer.Typer(help="EH-CLAP v3 Phase H: live RF-aware authentication CLI", no_args_is_help=True)
console = Console()

_FogConfigOpt = typer.Option(None, "--fog-config", help=f"Path to fog config.yaml (default: {DEFAULT_APP_CONFIG_PATH})")
_AuthConfigOpt = typer.Option(
    None, "--auth-config", help=f"Path to authentication.yaml (default: {DEFAULT_CONFIG_PATH})"
)


@app.command()
def run(
    fog_config_path: Path | None = _FogConfigOpt,
    auth_config_path: Path | None = _AuthConfigOpt,
    max_packets: int | None = typer.Option(None, help="Stop after N packets (default: run until source is exhausted)"),
) -> None:
    """Drive the full RF-aware pipeline from whichever sources the configs select."""
    fog_cfg = load_full_config(fog_config_path)
    auth_cfg = load_authentication_config(auth_config_path)
    console.print(
        f"[bold cyan]fog source:[/] {fog_cfg.app.source.type.value}  "
        f"[bold cyan]rf source:[/] {auth_cfg.rf_capture.source_type.value}  "
        f"[bold cyan]mode:[/] {auth_cfg.authentication_mode.value}  "
        f"[bold cyan]decisions:[/] {auth_cfg.decisions_csv_path}"
    )
    receiver = LiveReceiver(fog_cfg, auth_cfg)
    try:
        processed = receiver.run(max_packets=max_packets)
    except KeyboardInterrupt:
        console.print("[yellow]interrupted[/]")
        processed = -1
    finally:
        receiver.close()
    console.print(f"[bold green]processed {processed if processed >= 0 else 'some'} packets[/]")


@app.command()
def stats(auth_config_path: Path | None = _AuthConfigOpt) -> None:
    """Print a summary + per-device table from the decision log."""
    cfg = load_authentication_config(auth_config_path)
    engine = AuthenticationStatistics(cfg.decisions_csv_path)
    summary = engine.summary()

    if summary.get("total_packets", 0) == 0:
        console.print("[yellow]no decisions logged yet[/]")
        return

    table = Table(title="Authentication Summary")
    table.add_column("Metric")
    table.add_column("Value")
    for key, value in summary.items():
        table.add_row(key, f"{value:.4f}" if isinstance(value, float) else str(value))
    console.print(table)

    rates = engine.detection_rates()
    if rates.has_ground_truth:
        console.print(
            f"[bold cyan]False Accept Rate:[/] {rates.false_accept_rate:.4f}  "
            f"[bold cyan]False Reject Rate:[/] {rates.false_reject_rate:.4f}"
        )

    per_node = engine.per_node()
    if not per_node.empty:
        node_table = Table(title="Per-Device")
        for column in per_node.columns:
            node_table.add_column(str(column))
        for _, row in per_node.iterrows():
            node_table.add_row(*(f"{v:.4f}" if isinstance(v, float) else str(v) for v in row))
        console.print(node_table)


@app.command()
def dashboard(port: int = 8501) -> None:
    """Launch the Streamlit dashboard as a subprocess."""
    dashboard_path = Path(__file__).resolve().parents[1] / "dashboard" / "live_dashboard.py"
    cmd = [sys.executable, "-m", "streamlit", "run", str(dashboard_path), "--server.port", str(port)]
    console.print(f"[bold cyan]launching[/] {' '.join(cmd)}")
    subprocess.run(cmd, check=False)


@app.command("show-config")
def show_config(auth_config_path: Path | None = _AuthConfigOpt) -> None:
    """Print the fully resolved authentication configuration."""
    cfg = load_authentication_config(auth_config_path)
    console.print(cfg.model_dump())


if __name__ == "__main__":
    app()
