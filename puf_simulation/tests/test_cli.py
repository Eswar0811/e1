from __future__ import annotations

from pathlib import Path

import pytest
from typer.testing import CliRunner

from puf_simulation.app.cli import app

runner = CliRunner()


@pytest.fixture
def cli_config(tmp_path: Path) -> Path:
    """A full set of six YAML config files, sized small/fast for CLI tests."""
    (tmp_path / "synthetic.yaml").write_text("memory_size_bytes: 256\nseed: 55\n", encoding="utf-8")
    (tmp_path / "enrollment.yaml").write_text(
        "boot_count: 8\ndevice_id: cli-test-device\nreliability_mask_threshold: 0.8\n", encoding="utf-8"
    )
    (tmp_path / "reconstruction.yaml").write_text(
        "ecc:\n  name: repetition\n  repetition_factor: 3\n  secret_length_bits: 16\n"
        "monte_carlo:\n  trials_per_level: 3\n  noise_levels: [0.0, 0.1]\n  base_seed: 10\n",
        encoding="utf-8",
    )
    (tmp_path / "crypto.yaml").write_text(
        "algorithm: hkdf-sha256\nkey_length_bits: 128\nhkdf_info: cli-test\n", encoding="utf-8"
    )
    (tmp_path / "plots.yaml").write_text(
        "dpi: 300\nformats: [png]\nfigure_width_in: 3.0\nfigure_height_in: 2.0\n", encoding="utf-8"
    )
    config_path = tmp_path / "config.yaml"
    config_path.write_text(
        f"project_name: cli-test\nseed: 55\n"
        f"output_dir: {tmp_path / 'datasets'}\n"
        f"reports_dir: {tmp_path / 'reports'}\n"
        f"synthetic_config_path: {tmp_path / 'synthetic.yaml'}\n"
        f"enrollment_config_path: {tmp_path / 'enrollment.yaml'}\n"
        f"reconstruction_config_path: {tmp_path / 'reconstruction.yaml'}\n"
        f"crypto_config_path: {tmp_path / 'crypto.yaml'}\n"
        f"plots_config_path: {tmp_path / 'plots.yaml'}\n",
        encoding="utf-8",
    )
    return config_path


def test_show_config(cli_config: Path):
    result = runner.invoke(app, ["show-config", "--config", str(cli_config)])
    assert result.exit_code == 0
    assert "cli-test" in result.stdout


def test_generate_writes_files(cli_config: Path, tmp_path: Path):
    result = runner.invoke(app, ["generate", "--config", str(cli_config), "--count", "5", "--formats", "npy,json"])
    assert result.exit_code == 0
    assert (tmp_path / "datasets" / "seed-55" / "synthetic.npy").exists()
    assert (tmp_path / "datasets" / "seed-55" / "synthetic.json").exists()


def test_enroll_then_reconstruct(cli_config: Path, tmp_path: Path):
    enroll_result = runner.invoke(app, ["enroll", "--config", str(cli_config), "--dump-secret-for-testing"])
    assert enroll_result.exit_code == 0, enroll_result.stdout
    assert "device_key_fingerprint" in enroll_result.stdout

    helper_path = tmp_path / "datasets" / "seed-55" / "helper.json"
    assert helper_path.exists()

    reconstruct_result = runner.invoke(app, ["reconstruct", str(helper_path), "--config", str(cli_config)])
    assert reconstruct_result.exit_code == 0, reconstruct_result.stdout
    assert "SUCCESS" in reconstruct_result.stdout


def test_derive_key_from_dumped_secret(cli_config: Path, tmp_path: Path):
    import json

    import numpy as np

    from puf_simulation.core.math_utils import bits_to_bytes

    enroll_result = runner.invoke(app, ["enroll", "--config", str(cli_config), "--dump-secret-for-testing"])
    assert enroll_result.exit_code == 0

    secret_path = tmp_path / "datasets" / "seed-55" / "secret.debug.json"
    secret_bits = np.array(json.loads(secret_path.read_text())["secret_bits"], dtype=np.uint8)
    secret_hex = bits_to_bytes(secret_bits).hex()

    result = runner.invoke(app, ["derive-key", "--secret-hex", secret_hex, "--config", str(cli_config)])
    assert result.exit_code == 0
    assert "fingerprint" in result.stdout


def test_simulate_and_report(cli_config: Path, tmp_path: Path):
    sim_result = runner.invoke(
        app, ["simulate", "--config", str(cli_config), "--noise-levels", "0,0.1", "--trials-per-level", "3"]
    )
    assert sim_result.exit_code == 0, sim_result.stdout
    trials_csv = tmp_path / "reports" / "monte_carlo" / "trials.csv"
    assert trials_csv.exists()

    report_result = runner.invoke(app, ["report", "--config", str(cli_config), "--trials-csv", str(trials_csv)])
    assert report_result.exit_code == 0, report_result.stdout
    plots_dir = tmp_path / "reports" / "plots"
    assert any(plots_dir.iterdir())
