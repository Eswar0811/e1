from __future__ import annotations

import pytest
from pydantic import ValidationError

from energy_simulation.config.loader import load_full_config
from energy_simulation.config.schema import (
    AuthenticationConfig,
    AuthLevel,
    AuthPolicyConfig,
    HarvestingConfig,
    HarvestModel,
    PlotsConfig,
    SupercapConfig,
)


def test_default_config_files_load_and_validate():
    cfg = load_full_config()
    assert cfg.harvesting.model in set(HarvestModel)
    assert cfg.simulation.num_nodes >= 1
    assert set(cfg.authentication.levels) == set(AuthLevel)


def test_unknown_key_is_rejected():
    with pytest.raises(ValidationError):
        PlotsConfig.model_validate({"dpi": 300, "formats": ["png"], "not_a_field": 1})


def test_dpi_floor_enforced():
    with pytest.raises(ValidationError):
        PlotsConfig.model_validate({"dpi": 150})


def test_plot_formats_must_be_known():
    with pytest.raises(ValidationError):
        PlotsConfig.model_validate({"dpi": 300, "formats": ["gif"]})


def test_measured_model_requires_csv():
    with pytest.raises(ValidationError):
        HarvestingConfig.model_validate({"model": "measured"})


def test_user_profile_requires_two_points():
    with pytest.raises(ValidationError):
        HarvestingConfig.model_validate({"model": "user_profile", "user_profile": [[0.0, 100.0]]})


def test_supercap_voltage_ordering():
    with pytest.raises(ValidationError):
        SupercapConfig.model_validate({"min_voltage_v": 2.0, "initial_voltage_v": 1.0, "max_voltage_v": 2.7})


def test_auth_thresholds_must_descend():
    with pytest.raises(ValidationError):
        AuthPolicyConfig.model_validate({"critical_soc": 0.3, "high_soc": 0.6})


def test_authentication_requires_all_tiers():
    with pytest.raises(ValidationError):
        AuthenticationConfig.model_validate(
            {"levels": {"critical": {"energy_j": 1e-3, "ascon_rounds": 12, "security_weight": 1.0}}}
        )
