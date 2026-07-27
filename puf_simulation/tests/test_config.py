from __future__ import annotations

import pytest
from pydantic import ValidationError

from puf_simulation.config.loader import load_full_config
from puf_simulation.config.schema import CellMixConfig, ECCConfig, SyntheticConfig


def test_default_config_files_load_and_validate():
    cfg = load_full_config()
    assert cfg.synthetic.memory_size_bytes in (256, 512, 1024, 2048, 4096, 8192)
    assert cfg.enrollment.boot_count >= 3
    assert cfg.crypto.key_length_bits in (128, 192, 256)


def test_cell_mix_must_sum_to_one():
    with pytest.raises(ValidationError):
        CellMixConfig(stable_fraction=0.5, weak_fraction=0.5, unstable_fraction=0.5)


def test_invalid_memory_size_rejected():
    with pytest.raises(ValidationError):
        SyntheticConfig(memory_size_bytes=1000)


def test_repetition_factor_must_be_odd():
    with pytest.raises(ValidationError):
        ECCConfig(repetition_factor=4)


def test_strict_models_reject_unknown_fields():
    with pytest.raises(ValidationError):
        SyntheticConfig.model_validate({"memory_size_bytes": 1024, "totally_unknown_field": 1})
