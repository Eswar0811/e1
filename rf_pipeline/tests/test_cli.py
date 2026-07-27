from __future__ import annotations

from pathlib import Path

import pytest
from typer.testing import CliRunner

from rf_pipeline.app.cli import app

runner = CliRunner()


@pytest.fixture
def cli_config(tmp_path: Path) -> Path:
    """A full set of nine YAML config files, sized small/fast for CLI tests.

    ``preprocessing``/``synchronization``/``transforms``/``features``/``plots``
    are reused from the real ``rf_pipeline/config/`` defaults (paths resolved
    relative to the repo root by ``rf_pipeline.config.loader``) -- only the
    parts that need to be small/isolated (paths, dataset size, model,
    training) get their own tmp_path copies.
    """
    (tmp_path / "dataset.yaml").write_text(
        "dataset_name: cli-test\ndataset_version: 1.0.0\n"
        "synthetic:\n"
        "  num_devices: 3\n"
        "  bursts_per_device: 6\n"
        "  sample_rate_hz: 2000000.0\n"
        "  center_freq_hz: 433000000.0\n"
        "  symbol_rate_hz: 62500.0\n"
        "  burst_symbols: 32\n"
        "  snr_db_range: [15.0, 25.0]\n"
        "  burst_spacing_symbols: 16\n"
        "split:\n  train_fraction: 0.6\n  val_fraction: 0.2\n  test_fraction: 0.2\n  split_seed: 7\n",
        encoding="utf-8",
    )
    (tmp_path / "model.yaml").write_text(
        "architecture: lightweight_cnn\ninput_channels: 1\nnum_classes: 3\ndropout: 0.2\npretrained_backbone: false\n",
        encoding="utf-8",
    )
    (tmp_path / "training.yaml").write_text(
        "epochs: 2\nbatch_size: 4\nlearning_rate: 0.001\nweight_decay: 0.0001\noptimizer: adamw\n"
        "num_workers: 0\ndevice: cpu\ncheckpoint_every_epochs: 1\nseed: 7\n"
        "lr_scheduler:\n  name: none\n  step_size: 10\n  gamma: 0.5\n  patience: 4\n"
        "early_stopping:\n  enabled: false\n  patience: 8\n  min_delta: 0.0001\n",
        encoding="utf-8",
    )
    config_path = tmp_path / "config.yaml"
    config_path.write_text(
        f"project_name: cli-test\nseed: 7\n"
        f"paths:\n"
        f"  raw_dir: {tmp_path / 'raw'}\n"
        f"  processed_dir: {tmp_path / 'processed'}\n"
        f"  spectrogram_dir: {tmp_path / 'spectrograms'}\n"
        f"  models_dir: {tmp_path / 'models'}\n"
        f"  plots_dir: {tmp_path / 'plots'}\n"
        f"  reports_dir: {tmp_path / 'reports'}\n"
        f"  exports_dir: {tmp_path / 'exports'}\n"
        f"  db_path: {tmp_path / 'rf_pipeline.db'}\n"
        f"source:\n  type: synthetic\n  params: {{}}\n"
        f"dataset_config_path: {tmp_path / 'dataset.yaml'}\n"
        f"preprocessing_config_path: rf_pipeline/config/preprocessing.yaml\n"
        f"synchronization_config_path: rf_pipeline/config/synchronization.yaml\n"
        f"transforms_config_path: rf_pipeline/config/transforms.yaml\n"
        f"features_config_path: rf_pipeline/config/features.yaml\n"
        f"model_config_path: {tmp_path / 'model.yaml'}\n"
        f"training_config_path: {tmp_path / 'training.yaml'}\n"
        f"plots_config_path: rf_pipeline/config/plots.yaml\n",
        encoding="utf-8",
    )
    return config_path


def test_show_config(cli_config: Path):
    result = runner.invoke(app, ["show-config", "--config", str(cli_config)])
    assert result.exit_code == 0
    assert "cli-test" in result.stdout


def test_full_cli_workflow(cli_config: Path):
    run_id = "cli-test-run"

    preprocess_result = runner.invoke(app, ["preprocess", "--config", str(cli_config)])
    assert preprocess_result.exit_code == 0, preprocess_result.stdout
    assert "labels" in preprocess_result.stdout

    train_result = runner.invoke(app, ["train", "--config", str(cli_config), "--run-id", run_id])
    assert train_result.exit_code == 0, train_result.stdout
    assert run_id in train_result.stdout

    evaluate_result = runner.invoke(app, ["evaluate", run_id, "--config", str(cli_config)])
    assert evaluate_result.exit_code == 0, evaluate_result.stdout
    assert "accuracy" in evaluate_result.stdout

    report_result = runner.invoke(app, ["report", run_id, "--config", str(cli_config)])
    assert report_result.exit_code == 0, report_result.stdout
    assert "report.md" in report_result.stdout

    test_files = list((cli_config.parent / "processed" / "test").rglob("*.npy"))
    assert test_files, "preprocess should have written test-split .npy files"
    infer_result = runner.invoke(app, ["infer", str(test_files[0]), "--run-id", run_id, "--config", str(cli_config)])
    assert infer_result.exit_code == 0, infer_result.stdout
    assert "predicted:" in infer_result.stdout


def test_evaluate_without_prior_train_fails_clearly(cli_config: Path):
    result = runner.invoke(app, ["evaluate", "no-such-run", "--config", str(cli_config)])
    assert result.exit_code != 0
