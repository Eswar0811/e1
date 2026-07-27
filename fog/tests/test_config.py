from __future__ import annotations

import pytest
from pydantic import ValidationError

from fog.config.loader import load_full_config
from fog.config.schema import AppConfig, AuthConfig, SourceType


def test_load_full_config_from_repo_defaults():
    """The checked-in fog/config/*.yaml files must always load and validate."""
    cfg = load_full_config()
    assert cfg.app.source.type == SourceType.SIMULATION
    assert cfg.simulation.num_nodes > 0
    assert cfg.auth.simulated_keys
    assert cfg.database.path
    assert cfg.logging.level


def test_app_config_rejects_unknown_fields():
    with pytest.raises(ValidationError):
        AppConfig.model_validate({"app_name": "x", "totally_unknown_field": 1})


def test_app_config_rejects_bad_source_type():
    with pytest.raises(ValidationError):
        AppConfig.model_validate({"source": {"type": "carrier-pigeon"}})


def test_auth_config_defaults_are_sane():
    cfg = AuthConfig()
    assert cfg.hmac_digest_size == 16
    assert cfg.replay.sliding_window_size > 0
