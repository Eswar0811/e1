"""``ehclap-puf`` command-line entry point (Typer + Rich).

ehclap-puf capture      [--board node01] [--all]  # cold-boot SRAM captures -> raw/<board>/
ehclap-puf enroll       [--board node01] [--all]  # majority vote + helper data -> results/<board>/
ehclap-puf reconstruct  [--board node01] [--all]  # ECC reconstruction + key match -> reconstruction.csv
ehclap-puf analyze                                 # BER/HD/stability across boards -> results/summary.csv
ehclap-puf report                                   # summary.md / summary.tex / summary.html
ehclap-puf plots                                    # ber_histogram / hd_histogram / boxplot / heatmap / reference_bits
ehclap-puf all                                      # every stage above, in order, for every configured board
"""

from __future__ import annotations

from pathlib import Path

import typer
from rich.console import Console
from rich.table import Table

from experiment1 import analysis as analysis_mod
from experiment1.capture import SRAMCapture
from experiment1.config import load_experiment1_config
from experiment1.plots import save_all_plots
from experiment1.report import generate_reports
from experiment1.utils import configure_logging, set_global_seed

app = typer.Typer(help="EH-CLAP v3 Experiment 1 -- real-hardware SRAM-PUF characterization CLI", no_args_is_help=True)
console = Console()

_ConfigOpt = typer.Option(None, "--config", "-c", help="Path to configs/experiment1.yaml")
_BoardOpt = typer.Option(None, "--board", help="One configured board name, e.g. node01")
_AllOpt = typer.Option(False, "--all", help="Run for every board in configs/experiment1.yaml")


def _resolve_boards(cfg, board: str | None, all_: bool) -> list[str]:
    if all_:
        return list(cfg.boards)
    if board is None:
        raise typer.BadParameter("pass --board <name> or --all")
    if board not in cfg.boards:
        raise typer.BadParameter(f"--board must be one of {cfg.boards}, got {board!r}")
    return [board]


@app.command()
def capture(
    config_path: Path | None = _ConfigOpt,
    board: str | None = _BoardOpt,
    all_: bool = _AllOpt,
) -> None:
    """Run cold-boot SRAM captures for one board (or --all) -> raw/<board>/."""
    configure_logging()
    cfg = load_experiment1_config(config_path)
    set_global_seed(cfg.simulation.seed)
    boards = _resolve_boards(cfg, board, all_)

    sram_capture = SRAMCapture(cfg)
    table = Table(title="Captures")
    table.add_column("board")
    table.add_column("count")
    for b in boards:
        captures = sram_capture.capture_board(b)
        table.add_row(b, str(len(captures)))
    console.print(table)


@app.command()
def enroll(
    config_path: Path | None = _ConfigOpt,
    board: str | None = _BoardOpt,
    all_: bool = _AllOpt,
) -> None:
    """Majority-vote enrollment + ECC helper data for one board (or --all)."""
    configure_logging()
    cfg = load_experiment1_config(config_path)
    boards = _resolve_boards(cfg, board, all_)

    table = Table(title="Enrollment")
    table.add_column("board")
    table.add_column("reliable bits")
    table.add_column("reference key")
    for b in boards:
        enrollment, _helper, reference_key = analysis_mod.enroll_board(cfg, b)
        table.add_row(b, f"{enrollment.reliable_bit_count}/{enrollment.num_bits}", reference_key.hex()[:16] + "...")
    console.print(table)


@app.command()
def reconstruct(
    config_path: Path | None = _ConfigOpt,
    board: str | None = _BoardOpt,
    all_: bool = _AllOpt,
) -> None:
    """ECC reconstruction + key-match check against every fresh capture."""
    configure_logging()
    cfg = load_experiment1_config(config_path)
    boards = _resolve_boards(cfg, board, all_)

    table = Table(title="Reconstruction")
    table.add_column("board")
    table.add_column("checksum matches")
    table.add_column("key matches")
    for b in boards:
        df = analysis_mod.reconstruct_board(cfg, b)
        table.add_row(b, f"{int(df['success'].sum())}/{len(df)}", f"{int(df['key_match'].sum())}/{len(df)}")
    console.print(table)


@app.command()
def analyze(config_path: Path | None = _ConfigOpt) -> None:
    """Cross-board BER/HD/stability analysis -> results/summary.csv."""
    configure_logging()
    cfg = load_experiment1_config(config_path)
    df = analysis_mod.analyze(cfg)

    table = Table(title="Board summary")
    for col in ("board", "ber_mean", "mean_inter_hd", "key_match_rate", "stability"):
        table.add_column(col)
    for row in df.itertuples(index=False):
        row_dict = row._asdict()
        table.add_row(
            *(
                f"{row_dict[c]:.4g}" if isinstance(row_dict[c], float) else str(row_dict[c])
                for c in ("board", "ber_mean", "mean_inter_hd", "key_match_rate", "stability")
            )
        )
    console.print(table)


@app.command()
def report(config_path: Path | None = _ConfigOpt) -> None:
    """Generate summary.md / summary.tex / summary.html from results/summary.csv."""
    configure_logging()
    cfg = load_experiment1_config(config_path)
    df = analysis_mod.analyze(cfg)
    paths = generate_reports(cfg, df)
    for fmt, path in paths.items():
        console.print(f"wrote {fmt}: {path}")


@app.command()
def plots(config_path: Path | None = _ConfigOpt) -> None:
    """Generate ber_histogram / hd_histogram / boxplot / heatmap / reference_bits."""
    configure_logging()
    cfg = load_experiment1_config(config_path)
    written = save_all_plots(cfg)
    for path in written:
        console.print(f"wrote {path}")


@app.command("all")
def run_all(config_path: Path | None = _ConfigOpt) -> None:
    """Run capture -> enroll -> reconstruct -> analyze -> report -> plots for every configured board."""
    configure_logging()
    cfg = load_experiment1_config(config_path)
    set_global_seed(cfg.simulation.seed)

    sram_capture = SRAMCapture(cfg)
    for b in cfg.boards:
        sram_capture.capture_board(b)
        analysis_mod.enroll_board(cfg, b)
        analysis_mod.reconstruct_board(cfg, b)

    df = analysis_mod.analyze(cfg)
    generate_reports(cfg, df)
    save_all_plots(cfg)
    console.print(f"[bold green]done[/] -- wrote results for {len(cfg.boards)} board(s) under {cfg.output.output_dir}")


@app.command("show-config")
def show_config(config_path: Path | None = _ConfigOpt) -> None:
    """Print the fully resolved configuration."""
    cfg = load_experiment1_config(config_path)
    console.print(cfg.model_dump())


if __name__ == "__main__":
    app()
