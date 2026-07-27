from __future__ import annotations

from pathlib import Path

from typer.testing import CliRunner

from experiment3.cli import app
from experiment3.dataset import load_config

runner = CliRunner()


def test_cli_help_lists_all_commands():
    result = runner.invoke(app, ["--help"])
    assert result.exit_code == 0
    for command in ("train", "infer", "evaluate", "report"):
        assert command in result.stdout


def test_cli_train_infer_evaluate_report_roundtrip(tiny_train_config, tiny_dataset_root, tmp_path):
    train_result = runner.invoke(app, ["train", "--config", str(tiny_train_config)])
    assert train_result.exit_code == 0, train_result.stdout

    config = load_config(tiny_train_config)
    checkpoint = Path(config["checkpoint_path"]) / config["best_model_name"]
    assert checkpoint.exists()

    image_path = sorted((tiny_dataset_root / "node1_dataset" / "spectrograms").glob("*.png"))[0]
    infer_result = runner.invoke(app, ["infer", "--image", str(image_path), "--checkpoint", str(checkpoint)])
    assert infer_result.exit_code == 0, infer_result.stdout
    assert "predicted_node" in infer_result.stdout

    report_dir = tmp_path / "cli_reports"
    eval_result = runner.invoke(
        app, ["evaluate", "--checkpoint", str(checkpoint), "--split", "test", "--report-dir", str(report_dir)]
    )
    assert eval_result.exit_code == 0, eval_result.stdout
    assert (report_dir / "evaluation_test.json").exists()

    report_result = runner.invoke(
        app, ["report", "--checkpoint", str(checkpoint), "--report-dir", str(report_dir)]
    )
    assert report_result.exit_code == 0, report_result.stdout
    assert (report_dir / "report.md").exists()
