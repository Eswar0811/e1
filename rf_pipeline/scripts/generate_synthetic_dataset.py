#!/usr/bin/env python3
"""Generate + preprocess + synchronize + split the synthetic dataset via the
plain Python API (no CLI) -- equivalent to `rfpipe preprocess`. Run with:

    .venv/bin/python -m rf_pipeline.scripts.generate_synthetic_dataset
"""

from __future__ import annotations

from pathlib import Path

from rf_pipeline.config.loader import load_full_config, resolve_path
from rf_pipeline.datasets import SyntheticDeviceGenerator, build_manifest, stratified_split
from rf_pipeline.io.formats import write_numpy
from rf_pipeline.preprocessing import PreprocessingPipeline
from rf_pipeline.synchronization import SynchronizationPipeline


def main() -> None:
    cfg = load_full_config()

    generator = SyntheticDeviceGenerator(cfg.dataset.synthetic, seed=cfg.app.seed)
    recordings = generator.iter_dataset()
    print(f"generated {len(recordings)} recordings across {cfg.dataset.synthetic.num_devices} devices")

    pre_pipeline = PreprocessingPipeline(cfg.preprocessing)
    sync_pipeline = SynchronizationPipeline(cfg.synchronization)
    processed = []
    for recording in recordings:
        cleaned = pre_pipeline.run(recording)
        processed.extend(sync_pipeline.extract_bursts(cleaned))
    print(f"synchronized {len(processed)} bursts")

    splits = stratified_split(processed, cfg.dataset.split)
    processed_dir = resolve_path(Path(cfg.app.paths.processed_dir))
    for split_name, split_recordings in splits.items():
        for index, recording in enumerate(split_recordings):
            label = recording.label or "unlabeled"
            out_path = processed_dir / split_name / label / f"burst_{index:05d}.npy"
            out_path.parent.mkdir(parents=True, exist_ok=True)
            write_numpy(out_path, recording.samples)
        print(f"  {split_name}: {len(split_recordings)} bursts")

    manifest = build_manifest(cfg.dataset.dataset_name, cfg.dataset.dataset_version, cfg.app.seed, splits)
    manifest.save(processed_dir / "manifest.json")
    print(f"wrote {processed_dir}")


if __name__ == "__main__":
    main()
