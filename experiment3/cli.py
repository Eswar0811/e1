"""Phase G9 -- command line interface.

Commands (mirroring the train / infer / evaluate / report spec):

    python -m experiment3.cli train    --config configs/train.yaml
    python -m experiment3.cli infer    --image path/to/packet.png --checkpoint ...
    python -m experiment3.cli evaluate --checkpoint ... --split test
    python -m experiment3.cli report   --checkpoint ...

Not registered as the global ``rfpipe`` console script because that name is
already taken by the unrelated ``rf_pipeline`` package in this repo; invoke
via ``python -m experiment3.cli <command>``.
"""

from __future__ import annotations

import json
from pathlib import Path

import typer

from experiment3.dataset import load_dataset_splits
from experiment3.evaluate import DEFAULT_REPORT_DIR
from experiment3.evaluate import evaluate as run_evaluate
from experiment3.infer import DEFAULT_CHECKPOINT, load_checkpoint, predict
from experiment3.train import DEFAULT_CONFIG_PATH
from experiment3.train import train as run_train
from experiment3.visualization import plot_training_curves, plot_tsne_embeddings

app = typer.Typer(help="Experiment 3 RF fingerprint CNN pipeline.")


@app.command()
def train(config: Path = typer.Option(DEFAULT_CONFIG_PATH, help="Path to train.yaml")) -> None:
    """Train the CNN on the Phase F spectrogram dataset."""
    run_train(config)


@app.command()
def infer(
    image: Path = typer.Option(..., help="Path to a spectrogram PNG"),
    checkpoint: Path = typer.Option(DEFAULT_CHECKPOINT, help="Path to a trained checkpoint"),
) -> None:
    """Predict the source node for a single spectrogram."""
    result = predict(image, checkpoint)
    typer.echo(json.dumps(result, indent=2))


@app.command()
def evaluate(
    checkpoint: Path = typer.Option(DEFAULT_CHECKPOINT, help="Path to a trained checkpoint"),
    split: str = typer.Option("test", help="train | val | test"),
    report_dir: Path = typer.Option(DEFAULT_REPORT_DIR, help="Where to write metrics + plots"),
) -> None:
    """Compute confusion matrix, precision/recall/F1, ROC, and per-class accuracy."""
    run_evaluate(checkpoint, split, report_dir)


@app.command()
def report(
    checkpoint: Path = typer.Option(DEFAULT_CHECKPOINT, help="Path to a trained checkpoint"),
    report_dir: Path = typer.Option(DEFAULT_REPORT_DIR, help="Where to write the report bundle"),
) -> None:
    """Generate the full report bundle: training curves, confusion matrix, ROC, t-SNE, markdown summary."""
    report_dir = Path(report_dir)
    report_dir.mkdir(parents=True, exist_ok=True)

    model, idx_to_class, config, device = load_checkpoint(checkpoint)
    class_names = [idx_to_class[i] for i in sorted(idx_to_class)]

    history_path = Path(checkpoint).parent / "history.json"
    curves_path = None
    if history_path.exists():
        with open(history_path) as f:
            history = json.load(f)
        curves_path = plot_training_curves(history, report_dir / "training_curves.png")

    metrics = run_evaluate(checkpoint, split="test", report_dir=report_dir, make_plots=True)

    split_cfg = config.get("split", {})
    splits, _ = load_dataset_splits(
        dataset_root=config["dataset_root"],
        class_names=class_names,
        image_size=config.get("image_size", 128),
        grayscale=config.get("grayscale", True),
        train_ratio=split_cfg.get("train", 0.7),
        val_ratio=split_cfg.get("val", 0.15),
        test_ratio=split_cfg.get("test", 0.15),
        seed=split_cfg.get("seed", 42),
    )
    tsne_path = plot_tsne_embeddings(
        model, splits["test"], device, report_dir / "tsne_embeddings.png", class_names=class_names
    )

    lines = [
        "# Experiment 3 -- RF Fingerprint CNN Report",
        "",
        f"Checkpoint: `{checkpoint}`",
        f"Test samples: {metrics['num_samples']}",
        "",
        "## Overall Metrics",
        "",
        f"- Accuracy: {metrics['accuracy']:.4f}",
        f"- Precision (macro): {metrics['precision_macro']:.4f}",
        f"- Recall (macro): {metrics['recall_macro']:.4f}",
        f"- F1 (macro): {metrics['f1_macro']:.4f}",
        "",
        "## Per-class Accuracy",
        "",
        "| Class | Accuracy | Precision | Recall | F1 | ROC AUC |",
        "|---|---|---|---|---|---|",
    ]
    for name in class_names:
        lines.append(
            f"| {name} | {metrics['per_class_accuracy'][name]:.4f} | "
            f"{metrics['precision_per_class'][name]:.4f} | {metrics['recall_per_class'][name]:.4f} | "
            f"{metrics['f1_per_class'][name]:.4f} | {metrics['roc'][name]['auc']:.4f} |"
        )

    lines += ["", "## Plots", ""]
    if curves_path:
        lines.append(f"![training curves]({curves_path.name})")
    lines.append("![confusion matrix](confusion_matrix_test.png)")
    lines.append("![roc curves](roc_curves_test.png)")
    lines.append(f"![t-SNE embeddings]({tsne_path.name})")

    report_md = report_dir / "report.md"
    report_md.write_text("\n".join(lines) + "\n")
    typer.echo(f"Report written to {report_md}")


if __name__ == "__main__":
    app()
