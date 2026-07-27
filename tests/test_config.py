from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from authentication.config import (
    DEFAULT_CONFIG_PATH,
    AuthenticationConfig,
    AuthenticationMode,
    load_authentication_config,
)


def test_default_config_file_loads_and_validates() -> None:
    config = load_authentication_config()
    assert isinstance(config, AuthenticationConfig)
    assert config.authentication_mode is AuthenticationMode.ADAPTIVE
    assert config.node_mapping.node_id_to_rf_class[1] == "node1"


def test_default_config_path_points_at_configs_dir() -> None:
    assert DEFAULT_CONFIG_PATH == Path(__file__).resolve().parents[1] / "configs" / "authentication.yaml"


def test_confidence_thresholds_per_mode() -> None:
    config = load_authentication_config()
    assert config.confidence_threshold.for_mode(AuthenticationMode.HIGH_SECURITY) == pytest.approx(0.98)
    assert config.confidence_threshold.for_mode(AuthenticationMode.NORMAL) == pytest.approx(0.95)
    assert config.confidence_threshold.for_mode(AuthenticationMode.LOW_ENERGY) == pytest.approx(0.90)


def test_unknown_top_level_field_rejected() -> None:
    with pytest.raises(ValidationError):
        AuthenticationConfig.model_validate({"not_a_real_field": 1})


def test_confidence_threshold_out_of_range_rejected() -> None:
    with pytest.raises(ValidationError):
        AuthenticationConfig.model_validate({"confidence_threshold": {"normal": 1.5}})


def test_missing_config_file_raises(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        load_authentication_config(tmp_path / "does_not_exist.yaml")
