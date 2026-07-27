from __future__ import annotations

import pytest
from pydantic import ValidationError

from rf_pipeline.config.loader import load_full_config
from rf_pipeline.config.schema import PlotsConfig, SplitConfig, STFTConfig, SyntheticDatasetConfig


def test_load_full_config_defaults():
    cfg = load_full_config()
    assert cfg.dataset.synthetic.num_devices >= 2
    assert cfg.training.epochs > 0
    assert cfg.transforms.stft.n_fft > 0
    assert cfg.plots.dpi >= 300


def test_split_fractions_must_sum_to_one():
    with pytest.raises(ValidationError):
        SplitConfig(train_fraction=0.5, val_fraction=0.5, test_fraction=0.5)


def test_num_devices_must_be_at_least_two():
    with pytest.raises(ValidationError):
        SyntheticDatasetConfig(num_devices=1)


def test_plots_dpi_must_be_at_least_300():
    with pytest.raises(ValidationError):
        PlotsConfig(dpi=72)


def test_stft_hop_cannot_exceed_win_length():
    with pytest.raises(ValidationError):
        STFTConfig(win_length=128, hop_length=256)


def test_config_models_reject_unknown_fields():
    with pytest.raises(ValidationError):
        SplitConfig(train_fraction=0.7, val_fraction=0.15, test_fraction=0.15, bogus_field=1)
