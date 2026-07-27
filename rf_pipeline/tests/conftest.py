"""Shared fast fixtures: small dataset/model/training sizes so the suite runs quickly."""

from __future__ import annotations

import numpy as np
import pytest

from rf_pipeline.config.schema import (
    FeatureConfig,
    ImpairmentRanges,
    ModelConfig,
    SplitConfig,
    SyntheticDatasetConfig,
    TrainingConfig,
    TransformConfig,
)
from rf_pipeline.datasets.synthetic import SyntheticDeviceGenerator
from rf_pipeline.io.base import IQRecording


@pytest.fixture
def synthetic_config() -> SyntheticDatasetConfig:
    return SyntheticDatasetConfig(
        num_devices=3,
        bursts_per_device=6,
        sample_rate_hz=2_000_000.0,
        center_freq_hz=433_000_000.0,
        symbol_rate_hz=62_500.0,
        burst_symbols=32,
        snr_db_range=(15.0, 25.0),
        burst_spacing_symbols=16,
        impairments=ImpairmentRanges(),
    )


@pytest.fixture
def generator(synthetic_config: SyntheticDatasetConfig) -> SyntheticDeviceGenerator:
    return SyntheticDeviceGenerator(synthetic_config, seed=1234)


@pytest.fixture
def recordings(generator: SyntheticDeviceGenerator) -> list[IQRecording]:
    return generator.iter_dataset()


@pytest.fixture
def one_recording(recordings: list[IQRecording]) -> IQRecording:
    return recordings[0]


@pytest.fixture
def split_config() -> SplitConfig:
    return SplitConfig(train_fraction=0.6, val_fraction=0.2, test_fraction=0.2, split_seed=7)


@pytest.fixture
def transform_config() -> TransformConfig:
    return TransformConfig()


@pytest.fixture
def feature_config() -> FeatureConfig:
    return FeatureConfig(fixed_length_samples=1024)


@pytest.fixture
def model_config() -> ModelConfig:
    return ModelConfig(input_channels=1, num_classes=3, dropout=0.2)


@pytest.fixture
def training_config(tmp_path) -> TrainingConfig:
    return TrainingConfig(epochs=2, batch_size=4, num_workers=0)


@pytest.fixture
def rng() -> np.random.Generator:
    return np.random.default_rng(0)
