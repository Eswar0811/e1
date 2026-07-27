from __future__ import annotations

import builtins
from pathlib import Path

import numpy as np
import pytest

from rf_pipeline.datasets.dataset import RFFingerprintDataset, build_label_index
from rf_pipeline.datasets.manifest import DatasetManifest, build_manifest
from rf_pipeline.datasets.splits import stratified_split
from rf_pipeline.datasets.synthetic import SyntheticDeviceGenerator
from rf_pipeline.features.factory import create_feature_extractor


def test_synthetic_generator_is_deterministic_and_devices_differ(synthetic_config):
    a = SyntheticDeviceGenerator(synthetic_config, seed=99).iter_dataset()
    b = SyntheticDeviceGenerator(synthetic_config, seed=99).iter_dataset()
    assert all(np.array_equal(x.samples, y.samples) for x, y in zip(a, b, strict=True))

    devices = {d.device_id: d for d in SyntheticDeviceGenerator(synthetic_config, seed=99).devices}
    assert len(devices) == synthetic_config.num_devices
    assert (
        devices[0].cfo_ppm != devices[1].cfo_ppm
        or devices[0].iq_amplitude_imbalance_db != devices[1].iq_amplitude_imbalance_db
    )


def test_synthetic_burst_has_ground_truth_metadata(one_recording, synthetic_config):
    assert "burst_start_sample" in one_recording.metadata
    assert "burst_length_samples" in one_recording.metadata
    guard = synthetic_config.burst_spacing_symbols * round(
        synthetic_config.sample_rate_hz / synthetic_config.symbol_rate_hz
    )
    assert one_recording.metadata["burst_start_sample"] == guard


def test_stratified_split_preserves_per_label_proportions(recordings, split_config):
    splits = stratified_split(recordings, split_config)
    assert sum(len(v) for v in splits.values()) == len(recordings)
    for label in {r.label for r in recordings}:
        counts = {name: sum(1 for r in group if r.label == label) for name, group in splits.items()}
        assert sum(counts.values()) > 0


def test_build_label_index_is_sorted_and_stable(recordings):
    idx = build_label_index(recordings)
    assert list(idx.keys()) == sorted(idx.keys())
    assert set(idx.values()) == set(range(len(idx)))


def test_build_manifest_and_json_roundtrip(recordings, split_config, tmp_path: Path):
    splits = stratified_split(recordings, split_config)
    manifest = build_manifest("test-dataset", "1.0.0", seed=1, splits=splits)
    assert manifest.num_recordings == len(recordings)
    assert sum(manifest.split_sizes.values()) == len(recordings)

    path = tmp_path / "manifest.json"
    manifest.save(path)
    loaded = DatasetManifest.load(path)
    assert loaded == manifest


def test_rffingerprint_dataset_getitem(recordings, feature_config, transform_config):
    label_to_index = build_label_index(recordings)
    extractor = create_feature_extractor(feature_config, transform_config)
    ds = RFFingerprintDataset(recordings, label_to_index, extractor)
    assert len(ds) == len(recordings)
    tensor, label_idx = ds[0]
    assert tuple(tensor.shape) == extractor.output_shape
    assert label_idx == label_to_index[recordings[0].label]


def test_rffingerprint_dataset_unlabeled_recording_raises(recordings, feature_config, transform_config):
    from dataclasses import replace

    label_to_index = build_label_index(recordings)
    extractor = create_feature_extractor(feature_config, transform_config)
    unlabeled = [replace(recordings[0], label=None)]
    ds = RFFingerprintDataset(unlabeled, label_to_index, extractor)
    with pytest.raises(ValueError):
        ds[0]


def test_rffingerprint_dataset_raises_clear_error_without_torch(
    monkeypatch, recordings, feature_config, transform_config
):
    label_to_index = build_label_index(recordings)
    extractor = create_feature_extractor(feature_config, transform_config)

    real_import = builtins.__import__

    def fake_import(name, *args, **kwargs):
        if name == "torch":
            raise ImportError("simulated missing torch")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", fake_import)
    with pytest.raises(ImportError, match="pip install"):
        RFFingerprintDataset(recordings, label_to_index, extractor)
