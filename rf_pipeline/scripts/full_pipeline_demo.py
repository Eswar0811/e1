#!/usr/bin/env python3
"""End-to-end example: synthetic generation -> preprocessing -> synchronization
-> feature extraction -> CNN training -> inference -> evaluation -> a
Markdown report, all via the plain Python API (no CLI). Uses a small,
fast dataset/training configuration so it runs in well under a minute.
Run with:

    .venv/bin/python -m rf_pipeline.scripts.full_pipeline_demo
"""

from __future__ import annotations

from pathlib import Path

from torch.utils.data import DataLoader

from rf_pipeline.config.loader import load_full_config, resolve_path
from rf_pipeline.datasets import RFFingerprintDataset, build_label_index, stratified_split
from rf_pipeline.datasets.synthetic import SyntheticDeviceGenerator
from rf_pipeline.evaluation import compute_metrics
from rf_pipeline.features.factory import create_feature_extractor
from rf_pipeline.inference import InferenceEngine
from rf_pipeline.models import create_model
from rf_pipeline.preprocessing import PreprocessingPipeline
from rf_pipeline.reports import generate_run_report
from rf_pipeline.synchronization import SynchronizationPipeline
from rf_pipeline.training import Trainer, set_seed


def main() -> None:
    cfg = load_full_config()

    # Small/fast overrides so the demo runs quickly -- see docs/dataset_guide.md
    # and docs/training_guide.md for the production-sized defaults.
    cfg.dataset.synthetic.num_devices = 4
    cfg.dataset.synthetic.bursts_per_device = 30
    cfg.features.fixed_length_samples = 2048
    cfg.training.epochs = 5
    cfg.training.batch_size = 8
    set_seed(cfg.training.seed)

    # Phase F1/F2/F3 -- generate, clean, and synchronize.
    generator = SyntheticDeviceGenerator(cfg.dataset.synthetic, seed=cfg.app.seed)
    recordings = generator.iter_dataset()
    pre_pipeline = PreprocessingPipeline(cfg.preprocessing)
    sync_pipeline = SynchronizationPipeline(cfg.synchronization)
    processed = []
    for recording in recordings:
        cleaned = pre_pipeline.run(recording)
        processed.extend(sync_pipeline.extract_bursts(cleaned))
    print(f"generated + synchronized {len(processed)} bursts from {cfg.dataset.synthetic.num_devices} devices")

    # Phase F5/F11 -- features + split.
    splits = stratified_split(processed, cfg.dataset.split)
    label_to_index = build_label_index(processed)
    index_to_label = {v: k for k, v in label_to_index.items()}
    extractor = create_feature_extractor(cfg.features, cfg.transforms)
    cfg.model.input_channels = extractor.output_shape[0]
    cfg.model.num_classes = len(label_to_index)
    print(f"feature kind={cfg.features.kind.value} shape={extractor.output_shape} num_classes={cfg.model.num_classes}")

    # RFFingerprintDataset is duck-typed (__len__/__getitem__), not a torch.utils.data.Dataset
    # subclass, since it must stay importable without torch -- see datasets/dataset.py.
    train_loader: DataLoader = DataLoader(
        RFFingerprintDataset(splits["train"], label_to_index, extractor),  # type: ignore[arg-type]
        batch_size=cfg.training.batch_size,
        shuffle=True,
    )
    val_loader: DataLoader = DataLoader(
        RFFingerprintDataset(splits["val"], label_to_index, extractor),  # type: ignore[arg-type]
        batch_size=cfg.training.batch_size,
    )

    # Phase F6 -- train.
    run_dir = resolve_path(Path(cfg.app.paths.models_dir)) / "demo"
    model = create_model(cfg.model)
    trainer = Trainer(model, cfg.training, checkpoint_dir=run_dir)
    history = trainer.fit(train_loader, val_loader)
    print(
        f"trained {cfg.model.architecture.value}: "
        f"best_epoch={history.best_epoch} best_val_loss={history.best_val_loss:.4f}"
    )

    # Phase F7/F8 -- infer + evaluate on the held-out test split.
    engine = InferenceEngine(trainer.model, extractor, index_to_label)
    results = engine.predict_batch(splits["test"])
    metrics = compute_metrics(results, labels=sorted(label_to_index))
    print(f"test accuracy={metrics.accuracy:.3f} f1={metrics.f1_macro:.3f} roc_auc={metrics.roc_auc_macro}")

    # Phase F9/F10 -- report + figures.
    report_dir = resolve_path(Path(cfg.app.paths.reports_dir)) / "demo"
    paths = generate_run_report(
        "demo", metrics, results, history, report_dir, cfg.plots, cfg.dataset.dataset_name, cfg.model.architecture.value
    )
    print(f"wrote {paths.markdown}")


if __name__ == "__main__":
    main()
