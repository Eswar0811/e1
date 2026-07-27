"""Stratified train/val/test splitting (Phase F11)."""

from __future__ import annotations

from collections import defaultdict

import numpy as np

from rf_pipeline.config.schema import SplitConfig
from rf_pipeline.io.base import IQRecording


def stratified_split(recordings: list[IQRecording], split_config: SplitConfig) -> dict[str, list[IQRecording]]:
    """Split ``recordings`` into train/val/test, preserving each label's proportion in every split."""
    rng = np.random.default_rng(split_config.split_seed)
    by_label: dict[str | None, list[IQRecording]] = defaultdict(list)
    for recording in recordings:
        by_label[recording.label].append(recording)

    splits: dict[str, list[IQRecording]] = {"train": [], "val": [], "test": []}
    for items in by_label.values():
        order = rng.permutation(len(items))
        n_train = int(round(len(items) * split_config.train_fraction))
        n_val = int(round(len(items) * split_config.val_fraction))

        splits["train"].extend(items[i] for i in order[:n_train])
        splits["val"].extend(items[i] for i in order[n_train : n_train + n_val])
        splits["test"].extend(items[i] for i in order[n_train + n_val :])

    return splits
