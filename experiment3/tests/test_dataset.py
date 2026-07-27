from __future__ import annotations

import pytest
import torch

from experiment3.dataset import (
    build_samples,
    discover_node_dirs,
    get_dataloaders,
    load_dataset_splits,
    stratified_split,
)


def test_discover_node_dirs_finds_phase_f_layout(tiny_dataset_root):
    node_dirs = discover_node_dirs(tiny_dataset_root)
    assert set(node_dirs) == {"node1", "node2", "node3"}
    for image_dir in node_dirs.values():
        assert image_dir.name == "spectrograms"


def test_discover_node_dirs_missing_class_raises(tiny_dataset_root):
    with pytest.raises(FileNotFoundError):
        discover_node_dirs(tiny_dataset_root, class_names=["node1", "node4"])


def test_build_samples_labels_are_class_index(tiny_dataset_root):
    samples, class_to_idx = build_samples(tiny_dataset_root, class_names=["node1", "node2", "node3"])
    assert class_to_idx == {"node1": 0, "node2": 1, "node3": 2}
    assert len(samples) == 24  # 8 images x 3 classes
    for s in samples:
        assert s.label == class_to_idx[s.class_name]


def test_stratified_split_covers_every_class_in_every_split(tiny_dataset_root):
    samples, _ = build_samples(tiny_dataset_root, class_names=["node1", "node2", "node3"])
    train, val, test = stratified_split(samples, 0.6, 0.2, 0.2, seed=42)

    assert len(train) + len(val) + len(test) == len(samples)
    for split in (train, val, test):
        labels_present = {s.label for s in split}
        assert labels_present == {0, 1, 2}


def test_stratified_split_rejects_bad_ratios(tiny_dataset_root):
    samples, _ = build_samples(tiny_dataset_root, class_names=["node1", "node2", "node3"])
    with pytest.raises(ValueError):
        stratified_split(samples, 0.5, 0.5, 0.5, seed=42)


def test_dataset_items_are_normalized_to_unit_range(tiny_dataset_root):
    splits, _ = load_dataset_splits(
        dataset_root=tiny_dataset_root,
        class_names=["node1", "node2", "node3"],
        image_size=32,
        grayscale=True,
        train_ratio=0.6,
        val_ratio=0.2,
        test_ratio=0.2,
        seed=42,
    )
    image, label = splits["train"][0]
    assert isinstance(image, torch.Tensor)
    assert image.shape == (1, 32, 32)
    assert image.min() >= 0.0 and image.max() <= 1.0
    assert isinstance(label.item(), int)


def test_get_dataloaders_batches_correctly(tiny_dataset_root):
    splits, _ = load_dataset_splits(
        dataset_root=tiny_dataset_root,
        class_names=["node1", "node2", "node3"],
        image_size=32,
        train_ratio=0.6,
        val_ratio=0.2,
        test_ratio=0.2,
        seed=42,
    )
    loaders = get_dataloaders(splits, batch_size=4, num_workers=0)
    images, labels = next(iter(loaders["train"]))
    assert images.shape[0] <= 4
    assert images.shape[1:] == (1, 32, 32)
    assert labels.shape[0] == images.shape[0]
