"""``pufsim`` command-line entry point (Typer + Rich).

pufsim generate      # synthetic SRAM boot images -> datasets/
pufsim enroll         # enrollment + helper data (binary/json/c-header/nvs) -> datasets/
pufsim reconstruct     # noisy re-capture + helper data -> recovered secret / key fingerprint
pufsim derive-key       # standalone KDF utility
pufsim simulate          # Monte Carlo noise sweep -> reports/ (csv/json/sqlite)
pufsim report              # publication-quality figures -> reports/plots/
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
import typer
from rich.console import Console
from rich.table import Table

from puf_simulation.config.loader import load_full_config, resolve_path
from puf_simulation.core.math_utils import bytes_to_bits
from puf_simulation.crypto.kdf import derive_key, export_key
from puf_simulation.enrollment import export as enrollment_export
from puf_simulation.enrollment.engine import EnrollmentEngine
from puf_simulation.enrollment.reliability import class_counts
from puf_simulation.experiments.monte_carlo import MonteCarloRunner
from puf_simulation.helper_data import export as hd_export
from puf_simulation.helper_data.ecc import create_ecc
from puf_simulation.helper_data.generator import HelperDataGenerator
from puf_simulation.reconstruction.engine import ReconstructionEngine
from puf_simulation.statistics.engine import StatisticsEngine
from puf_simulation.statistics.engine import export_csv as stats_export_csv
from puf_simulation.statistics.engine import export_json as stats_export_json
from puf_simulation.statistics.engine import export_sqlite as stats_export_sqlite
from puf_simulation.synthetic import export as synthetic_export
from puf_simulation.synthetic.generator import SRAMGenerator
from puf_simulation.synthetic.noise import NoiseProfile
from puf_simulation.visualization.plots import save_all_enrollment_plots, save_all_monte_carlo_plots

app = typer.Typer(help="EH-CLAP v3 SRAM PUF simulation & validation CLI (Phase D)", no_args_is_help=True)
console = Console()

_ConfigOpt = typer.Option(None, "--config", "-c", help="Path to puf_simulation/config/config.yaml")
# A large, fixed sentinel spawn_key namespaced away from any real boot_index
# (SRAMGenerator._boot_rng uses spawn_key=(boot_index,)) so the CLI's own
# helper-secret RNG never coincides with a boot stream for the same seed.
_CLI_HELPER_SECRET_SPAWN_KEY = 2**32 - 2
_CLI_RECAPTURE_BOOT_INDEX = 900_000


def _device_dir(cfg, seed: int) -> Path:
    return resolve_path(Path(cfg.app.output_dir)) / f"seed-{seed}"


@app.command()
def generate(
    config_path: Path | None = _ConfigOpt,
    seed: int | None = typer.Option(None, help="Override synthetic.yaml seed"),
    count: int = typer.Option(20, help="Number of boot images to generate"),
    formats: str = typer.Option("npy,json", help="Comma-separated subset of: npy, csv, json, binary"),
) -> None:
    """Phase D1: fabricate a synthetic device and capture N power-up images."""
    cfg = load_full_config(config_path)
    synth_cfg = cfg.synthetic.model_copy(update={"seed": seed}) if seed is not None else cfg.synthetic
    gen = SRAMGenerator(synth_cfg)
    images = gen.generate_boots(count)

    out_dir = _device_dir(cfg, synth_cfg.seed)
    fmt_list = {f.strip() for f in formats.split(",")}
    written: list[Path] = []
    if "npy" in fmt_list:
        written.append(synthetic_export.export_numpy(images, out_dir / "synthetic.npy"))
    if "csv" in fmt_list:
        written.append(synthetic_export.export_csv(images, out_dir / "synthetic.csv"))
    if "json" in fmt_list:
        written.append(synthetic_export.export_json(images, out_dir / "synthetic.json"))
    if "binary" in fmt_list:
        written.append(synthetic_export.export_binary(images, out_dir / "synthetic.bin"))

    console.print(
        f"[bold cyan]generated[/] {count} boots -- memory={synth_cfg.memory_size_bytes}B seed={synth_cfg.seed}"
    )
    for path in written:
        console.print(f"  wrote {path}")


@app.command()
def enroll(
    config_path: Path | None = _ConfigOpt,
    seed: int | None = typer.Option(None, help="Override synthetic.yaml seed"),
    boot_count: int | None = typer.Option(None, help="Override enrollment.yaml boot_count"),
    dump_secret_for_testing: bool = typer.Option(
        False,
        "--dump-secret-for-testing",
        help="DEBUG ONLY: also persist the raw enrolled secret to disk. Never do this outside simulation.",
    ),
) -> None:
    """Phase D2-D5: enroll a device and publish its helper data."""
    cfg = load_full_config(config_path)
    synth_cfg = cfg.synthetic.model_copy(update={"seed": seed}) if seed is not None else cfg.synthetic
    gen = SRAMGenerator(synth_cfg)
    enrollment = EnrollmentEngine(cfg.enrollment).enroll(gen, boot_count=boot_count)

    ecc = create_ecc(cfg.reconstruction.ecc)
    secret_seed_seq = np.random.SeedSequence(synth_cfg.seed, spawn_key=(_CLI_HELPER_SECRET_SPAWN_KEY,))
    helper, secret = HelperDataGenerator(ecc).generate(enrollment, np.random.default_rng(secret_seed_seq))
    key = derive_key(secret, cfg.crypto)

    out_dir = _device_dir(cfg, synth_cfg.seed)
    written = [
        enrollment_export.export_npz(enrollment, out_dir / "enrollment.npz"),
        hd_export.export_binary(helper, out_dir / "helper.bin"),
        hd_export.export_json(helper, out_dir / "helper.json"),
        hd_export.export_c_header(helper, out_dir / "helper.h"),
        hd_export.export_nvs_image(helper, out_dir / "helper_nvs.json"),
    ]

    table = Table(title="Enrollment summary")
    table.add_column("metric")
    table.add_column("value")
    table.add_row("device_id", enrollment.metadata.device_id)
    table.add_row("memory_size_bytes", str(enrollment.metadata.memory_size_bytes))
    table.add_row("boot_count", str(enrollment.metadata.boot_count))
    table.add_row("reliable_bit_count", f"{enrollment.metadata.reliable_bit_count} / {enrollment.num_bits}")
    for cls_name, cls_count in class_counts(enrollment.reliability_class).items():
        table.add_row(f"class: {cls_name}", str(cls_count))
    table.add_row(
        "ecc", f"{helper.ecc_name} (codeword={helper.codeword_length_bits}b, secret={helper.secret_length_bits}b)"
    )
    table.add_row("device_key_fingerprint", key.fingerprint())
    console.print(table)
    for path in written:
        console.print(f"  wrote {path}")

    if dump_secret_for_testing:
        secret_path = out_dir / "secret.debug.json"
        secret_path.write_text(json.dumps({"secret_bits": secret.tolist()}), encoding="utf-8")
        console.print(
            f"[bold red]WARNING[/] wrote raw secret material to {secret_path} "
            "(--dump-secret-for-testing; never do this against real hardware)"
        )


@app.command()
def reconstruct(
    helper_data_path: Path = typer.Argument(..., help="helper.json or helper.bin written by `pufsim enroll`"),
    config_path: Path | None = _ConfigOpt,
    random_flip_prob: float = typer.Option(0.0, help="Extra injected random-flip noise for the re-capture"),
    temperature_c: float | None = typer.Option(None, help="Override nominal temperature for the re-capture"),
    voltage_v: float | None = typer.Option(None, help="Override nominal voltage for the re-capture"),
    aging_cycles: int = typer.Option(0, help="Simulated aging cycles since enrollment"),
    export_key_format: str | None = typer.Option(
        None, "--export-key", help="Print the derived key as 'hex' or 'base64' (omit to only print its fingerprint)"
    ),
) -> None:
    """Phase D6/D7: recover the enrolled secret from a noisy re-capture and derive its key."""
    cfg = load_full_config(config_path)
    helper = (
        hd_export.load_json(helper_data_path)
        if helper_data_path.suffix == ".json"
        else hd_export.load_binary(helper_data_path)
    )

    synth_cfg = cfg.synthetic.model_copy(
        update={"seed": helper.metadata.seed, "memory_size_bytes": helper.metadata.memory_size_bytes}
    )
    gen = SRAMGenerator(synth_cfg)
    noisy = gen.generate_boot(
        _CLI_RECAPTURE_BOOT_INDEX,
        temperature_c=temperature_c,
        voltage_v=voltage_v,
        aging_cycles=aging_cycles,
        noise=NoiseProfile(random_flip_prob=random_flip_prob),
    )

    ecc = create_ecc(cfg.reconstruction.ecc)
    if ecc.name != helper.ecc_name:
        raise typer.BadParameter(
            f"reconstruction.yaml selects ECC {ecc.name!r}, but helper data was enrolled with {helper.ecc_name!r}"
        )
    engine = ReconstructionEngine(ecc, max_residual_errors_warn=cfg.reconstruction.max_residual_errors_warn)
    result = engine.reconstruct(noisy, helper)

    status = "[bold green]SUCCESS[/]" if result.success else "[bold red]FAILURE[/]"
    console.print(f"{status} confidence={result.confidence:.3f}")
    for key_name, value in result.diagnostics.items():
        console.print(f"  {key_name}: {value}")

    if result.success and result.recovered_secret is not None:
        device_key = derive_key(result.recovered_secret, cfg.crypto)
        console.print(f"device_key_fingerprint: {device_key.fingerprint()}")
        if export_key_format:
            exported = export_key(device_key, export_key_format)
            console.print(f"[bold yellow]device_key ({export_key_format}):[/] {exported}")


@app.command("derive-key")
def derive_key_cmd(
    secret_hex: str = typer.Option(..., "--secret-hex", help="Secret bits as a hex string"),
    config_path: Path | None = _ConfigOpt,
    export_key_format: str | None = typer.Option(None, "--export-key", help="'hex' or 'base64'"),
) -> None:
    """Phase D7: standalone KDF utility over an explicit secret."""
    cfg = load_full_config(config_path)
    secret_bits = bytes_to_bits(bytes.fromhex(secret_hex), cfg.reconstruction.ecc.secret_length_bits)
    device_key = derive_key(secret_bits, cfg.crypto)
    console.print(
        f"length_bits={device_key.length_bits} algorithm={device_key.algorithm} fingerprint={device_key.fingerprint()}"
    )
    if export_key_format:
        exported = export_key(device_key, export_key_format)
        console.print(f"[bold yellow]device_key ({export_key_format}):[/] {exported}")


@app.command()
def simulate(
    config_path: Path | None = _ConfigOpt,
    noise_levels: str | None = typer.Option(None, help="Comma-separated override, e.g. '0,0.02,0.05,0.1'"),
    trials_per_level: int | None = typer.Option(None, help="Override reconstruction.yaml monte_carlo.trials_per_level"),
    base_seed: int | None = typer.Option(None, help="Override reconstruction.yaml monte_carlo.base_seed"),
) -> None:
    """Phase D8/D9: Monte Carlo enrollment/reconstruction trials across a noise sweep."""
    cfg = load_full_config(config_path)
    levels = [float(x) for x in noise_levels.split(",")] if noise_levels else None
    runner = MonteCarloRunner(cfg.synthetic, cfg.enrollment, cfg.reconstruction, cfg.crypto)
    df = runner.run(noise_levels=levels, trials_per_level=trials_per_level, base_seed=base_seed)

    reports_dir = resolve_path(Path(cfg.app.reports_dir)) / "monte_carlo"
    written = [
        stats_export_csv(df, reports_dir / "trials.csv"),
        stats_export_json(df, reports_dir / "trials.json"),
        stats_export_sqlite(df, reports_dir / "trials.sqlite"),
    ]

    summary = StatisticsEngine.summarize_by_group(df, "noise_level", "ber")
    table = Table(title="Monte Carlo summary (BER by noise level)")
    for col in summary.columns:
        table.add_column(col)
    for row in summary.itertuples(index=False):
        table.add_row(*(f"{v:.4f}" if isinstance(v, float) else str(v) for v in row))
    console.print(table)

    success = StatisticsEngine.success_probability(df["reconstruction_success"])
    console.print(
        f"[bold]reconstruction success:[/] {success.probability:.3f} "
        f"(95% CI [{success.ci_low:.3f}, {success.ci_high:.3f}], n={success.n})"
    )
    for path in written:
        console.print(f"  wrote {path}")


@app.command()
def report(
    config_path: Path | None = _ConfigOpt,
    trials_csv: Path | None = typer.Option(None, help="Reuse a `simulate` trials.csv instead of re-running"),
) -> None:
    """Phase D10/D11: full statistics + publication-quality figure suite."""
    cfg = load_full_config(config_path)
    plots_dir = resolve_path(Path(cfg.app.reports_dir)) / "plots"

    gen = SRAMGenerator(cfg.synthetic)
    enrollment = EnrollmentEngine(cfg.enrollment).enroll(gen)
    written = save_all_enrollment_plots(
        enrollment.reliability_score, enrollment.confidence, cfg.synthetic.memory_size_bytes, plots_dir, cfg.plots
    )

    df = (
        pd.read_csv(trials_csv)
        if trials_csv is not None
        else MonteCarloRunner(cfg.synthetic, cfg.enrollment, cfg.reconstruction, cfg.crypto).run()
    )
    written += save_all_monte_carlo_plots(df, plots_dir, cfg.plots)

    console.print(f"[bold green]wrote {len(written)} figures to {plots_dir}[/]")
    for path in written:
        console.print(f"  {path}")


@app.command("show-config")
def show_config(config_path: Path | None = _ConfigOpt) -> None:
    """Print the fully resolved configuration (all six YAML files merged)."""
    cfg = load_full_config(config_path)
    for name, section in (
        ("app", cfg.app),
        ("synthetic", cfg.synthetic),
        ("enrollment", cfg.enrollment),
        ("reconstruction", cfg.reconstruction),
        ("crypto", cfg.crypto),
        ("plots", cfg.plots),
    ):
        console.print(f"[bold cyan]{name}[/]")
        console.print(section.model_dump())


if __name__ == "__main__":
    app()
