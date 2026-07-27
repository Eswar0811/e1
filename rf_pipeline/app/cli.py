"""``rfpipe`` command-line entry point (Typer + Rich).

rfpipe preprocess   # IQ source -> preprocessing -> synchronization -> processed_dir/{train,val,test}/<label>/*.npy
rfpipe train        # processed_dir -> trained CNN checkpoint -> models_dir/<run_id>/
rfpipe evaluate     # checkpoint + processed_dir/test -> metrics -> reports_dir/<run_id>/ (csv/json/sqlite)
rfpipe report       # checkpoint + metrics -> Markdown report + figures -> reports_dir/<run_id>/
rfpipe infer        # checkpoint + one IQ file -> predicted device + confidence
rfpipe show-config  # print the fully resolved configuration
"""

from __future__ import annotations

import json
import uuid
from dataclasses import asdict
from pathlib import Path

import typer
from rich.console import Console
from rich.table import Table
from torch.utils.data import DataLoader

from rf_pipeline.config.loader import load_full_config, resolve_path
from rf_pipeline.config.schema import IQEncoding, ModelConfig
from rf_pipeline.datasets import RFFingerprintDataset, build_label_index, build_manifest, stratified_split
from rf_pipeline.evaluation import compute_metrics, export_metrics_csv, export_metrics_json, export_metrics_sqlite
from rf_pipeline.features.factory import create_feature_extractor
from rf_pipeline.inference import InferenceEngine
from rf_pipeline.io.base import IQRecording
from rf_pipeline.io.directory_source import DirectoryIQSource
from rf_pipeline.io.factory import create_iq_source
from rf_pipeline.io.file_source import FileIQSource
from rf_pipeline.io.formats import write_numpy
from rf_pipeline.models import create_model
from rf_pipeline.preprocessing import PreprocessingPipeline
from rf_pipeline.reports import generate_run_report
from rf_pipeline.synchronization import SynchronizationPipeline
from rf_pipeline.training import Trainer, TrainingHistory, set_seed
from rf_pipeline.training.trainer import EpochMetrics

app = typer.Typer(help="EH-CLAP v3 RTL-SDR RF fingerprinting pipeline CLI (Phase F)", no_args_is_help=True)
console = Console()

_ConfigOpt = typer.Option(None, "--config", "-c", help="Path to rf_pipeline/config/config.yaml")


def _run_dir(cfg, run_id: str) -> Path:
    return resolve_path(Path(cfg.app.paths.models_dir)) / run_id


def _report_dir(cfg, run_id: str) -> Path:
    return resolve_path(Path(cfg.app.paths.reports_dir)) / run_id


def _load_split(cfg, split: str) -> list[IQRecording]:
    root = resolve_path(Path(cfg.app.paths.processed_dir)) / split
    if not root.is_dir():
        raise typer.BadParameter(f"{root} not found -- run `rfpipe preprocess` first")
    with DirectoryIQSource(root, cfg.dataset.synthetic.sample_rate_hz, encoding=IQEncoding.NUMPY) as source:
        return list(source)


def _save_run_metadata(run_dir: Path, label_to_index: dict[str, int], model_config: ModelConfig) -> None:
    (run_dir / "labels.json").write_text(json.dumps(label_to_index, indent=2), encoding="utf-8")
    (run_dir / "model_config.json").write_text(model_config.model_dump_json(indent=2), encoding="utf-8")


def _load_run_metadata(run_dir: Path) -> tuple[dict[str, int], ModelConfig]:
    label_to_index = json.loads((run_dir / "labels.json").read_text(encoding="utf-8"))
    model_config = ModelConfig.model_validate_json((run_dir / "model_config.json").read_text(encoding="utf-8"))
    return label_to_index, model_config


def _save_history(run_dir: Path, history: TrainingHistory) -> None:
    payload = {
        "epochs": [asdict(e) for e in history.epochs],
        "best_val_loss": history.best_val_loss,
        "best_epoch": history.best_epoch,
        "stopped_early": history.stopped_early,
    }
    (run_dir / "history.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")


def _load_history(run_dir: Path) -> TrainingHistory | None:
    path = run_dir / "history.json"
    if not path.exists():
        return None
    payload = json.loads(path.read_text(encoding="utf-8"))
    return TrainingHistory(
        epochs=[EpochMetrics(**e) for e in payload["epochs"]],
        best_val_loss=payload["best_val_loss"],
        best_epoch=payload["best_epoch"],
        stopped_early=payload["stopped_early"],
    )


def _load_engine(cfg, run_id: str) -> InferenceEngine:
    run_dir = _run_dir(cfg, run_id)
    label_to_index, model_config = _load_run_metadata(run_dir)
    index_to_label = {v: k for k, v in label_to_index.items()}

    model = create_model(model_config)
    import torch

    checkpoint = torch.load(run_dir / "best.pt", map_location="cpu", weights_only=False)
    model.load_state_dict(checkpoint["model_state"])

    extractor = create_feature_extractor(cfg.features, cfg.transforms)
    return InferenceEngine(model, extractor, index_to_label)


def _evaluate_run(cfg, run_id: str):
    engine = _load_engine(cfg, run_id)
    test_recordings = _load_split(cfg, "test")
    results = engine.predict_batch(test_recordings)
    labels = sorted(engine.index_to_label.values())
    metrics = compute_metrics(results, labels)
    return metrics, results


@app.command()
def preprocess(config_path: Path | None = _ConfigOpt) -> None:
    """Phase F2/F3: IQ source -> preprocessing chain -> synchronization -> processed_dir/{train,val,test}."""
    cfg = load_full_config(config_path)
    set_seed(cfg.app.seed)

    with create_iq_source(cfg.app.source, dataset_config=cfg.dataset, seed=cfg.app.seed) as source:
        recordings = list(source)

    pre_pipeline = PreprocessingPipeline(cfg.preprocessing)
    sync_pipeline = SynchronizationPipeline(cfg.synchronization)

    processed: list[IQRecording] = []
    for recording in recordings:
        cleaned = pre_pipeline.run(recording)
        processed.extend(sync_pipeline.extract_bursts(cleaned))

    splits = stratified_split(processed, cfg.dataset.split)
    processed_dir = resolve_path(Path(cfg.app.paths.processed_dir))
    for split_name, split_recordings in splits.items():
        for index, recording in enumerate(split_recordings):
            label = recording.label or "unlabeled"
            out_path = processed_dir / split_name / label / f"burst_{index:05d}.npy"
            out_path.parent.mkdir(parents=True, exist_ok=True)
            write_numpy(out_path, recording.samples)

    manifest = build_manifest(cfg.dataset.dataset_name, cfg.dataset.dataset_version, cfg.app.seed, splits)
    manifest.save(processed_dir / "manifest.json")

    table = Table(title="preprocess summary")
    table.add_column("split")
    table.add_column("recordings")
    for split_name, split_recordings in splits.items():
        table.add_row(split_name, str(len(split_recordings)))
    console.print(table)
    console.print(f"[bold cyan]labels:[/] {manifest.labels}")
    console.print(f"wrote {processed_dir}")


@app.command()
def train(
    config_path: Path | None = _ConfigOpt,
    run_id: str | None = typer.Option(None, help="Run identifier (default: random UUID prefix)"),
) -> None:
    """Phase F6: train the configured CNN architecture on processed_dir/{train,val}."""
    cfg = load_full_config(config_path)
    set_seed(cfg.training.seed)
    run_id = run_id or f"run-{uuid.uuid4().hex[:8]}"

    train_recordings = _load_split(cfg, "train")
    val_recordings = _load_split(cfg, "val")
    label_to_index = build_label_index(train_recordings + val_recordings)

    extractor = create_feature_extractor(cfg.features, cfg.transforms)
    model_config = cfg.model.model_copy(
        update={"input_channels": extractor.output_shape[0], "num_classes": len(label_to_index)}
    )

    # RFFingerprintDataset is duck-typed (__len__/__getitem__), not a torch.utils.data.Dataset
    # subclass, since it must stay importable without torch -- see datasets/dataset.py.
    train_loader: DataLoader = DataLoader(
        RFFingerprintDataset(train_recordings, label_to_index, extractor),  # type: ignore[arg-type]
        batch_size=cfg.training.batch_size,
        shuffle=True,
    )
    val_loader: DataLoader = DataLoader(
        RFFingerprintDataset(val_recordings, label_to_index, extractor),  # type: ignore[arg-type]
        batch_size=cfg.training.batch_size,
    )

    model = create_model(model_config)
    run_dir = _run_dir(cfg, run_id)
    trainer = Trainer(model, cfg.training, checkpoint_dir=run_dir)
    history = trainer.fit(train_loader, val_loader)

    _save_run_metadata(run_dir, label_to_index, model_config)
    _save_history(run_dir, history)

    console.print(f"[bold green]run_id:[/] {run_id}")
    console.print(
        f"best_epoch={history.best_epoch} best_val_loss={history.best_val_loss:.4f} "
        f"stopped_early={history.stopped_early}"
    )
    console.print(f"wrote {run_dir}")


@app.command()
def evaluate(run_id: str = typer.Argument(...), config_path: Path | None = _ConfigOpt) -> None:
    """Phase F8: evaluate a trained run against processed_dir/test -> CSV/JSON/SQLite."""
    cfg = load_full_config(config_path)
    metrics, results = _evaluate_run(cfg, run_id)

    report_dir = _report_dir(cfg, run_id)
    export_metrics_csv(metrics, report_dir / "metrics.csv")
    export_metrics_json(metrics, report_dir / "metrics.json")
    export_metrics_sqlite(
        metrics,
        results,
        resolve_path(Path(cfg.app.paths.db_path)),
        run_id=run_id,
        dataset_name=cfg.dataset.dataset_name,
        model_architecture=cfg.model.architecture.value,
    )

    table = Table(title=f"evaluate: {run_id}")
    table.add_column("metric")
    table.add_column("value")
    for name in ("accuracy", "precision_macro", "recall_macro", "f1_macro", "roc_auc_macro", "mean_latency_ms"):
        value = getattr(metrics, name)
        table.add_row(name, f"{value:.4f}" if isinstance(value, float) else str(value))
    console.print(table)
    console.print(f"wrote {report_dir}")


@app.command()
def report(run_id: str = typer.Argument(...), config_path: Path | None = _ConfigOpt) -> None:
    """Phase F9: Markdown report + figures for a trained/evaluated run."""
    cfg = load_full_config(config_path)
    metrics, results = _evaluate_run(cfg, run_id)
    history = _load_history(_run_dir(cfg, run_id))

    paths = generate_run_report(
        run_id,
        metrics,
        results,
        history,
        _report_dir(cfg, run_id),
        cfg.plots,
        cfg.dataset.dataset_name,
        cfg.model.architecture.value,
    )
    console.print(f"[bold green]wrote[/] {paths.markdown}")
    for figure in paths.figures:
        console.print(f"  {figure}")


@app.command()
def infer(
    iq_path: Path = typer.Argument(..., help="A single .npy/.cf32/.cs16 IQ recording"),
    run_id: str = typer.Option(..., help="Trained run to load"),
    encoding: IQEncoding = typer.Option(IQEncoding.NUMPY, help="IQ file encoding"),
    top_k: int = typer.Option(3, help="Number of top predictions to show"),
    config_path: Path | None = _ConfigOpt,
) -> None:
    """Phase F7: predict the source device for one IQ recording."""
    cfg = load_full_config(config_path)
    engine = _load_engine(cfg, run_id)

    with FileIQSource(iq_path, cfg.dataset.synthetic.sample_rate_hz, encoding=encoding) as source:
        recording = source.read()
    assert recording is not None

    cleaned = PreprocessingPipeline(cfg.preprocessing).run(recording)
    bursts = SynchronizationPipeline(cfg.synchronization).extract_bursts(cleaned)
    target = bursts[0] if bursts else cleaned

    result = engine.predict(target)
    console.print(f"[bold cyan]predicted:[/] {result.predicted_label} (confidence={result.confidence:.4f})")
    console.print(f"latency_ms={result.latency_ms:.3f}")
    for label, prob in engine.top_k(result, top_k):
        console.print(f"  {label}: {prob:.4f}")


@app.command("show-config")
def show_config(config_path: Path | None = _ConfigOpt) -> None:
    """Print the fully resolved configuration (all nine YAML files merged)."""
    cfg = load_full_config(config_path)
    for name, section in (
        ("app", cfg.app),
        ("dataset", cfg.dataset),
        ("preprocessing", cfg.preprocessing),
        ("synchronization", cfg.synchronization),
        ("transforms", cfg.transforms),
        ("features", cfg.features),
        ("model", cfg.model),
        ("training", cfg.training),
        ("plots", cfg.plots),
    ):
        console.print(f"[bold cyan]{name}[/]")
        console.print(section.model_dump())


if __name__ == "__main__":
    app()
