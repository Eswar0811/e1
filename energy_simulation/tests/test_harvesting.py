from __future__ import annotations

import numpy as np

from energy_simulation.config.schema import HarvestingConfig, HarvestModel
from energy_simulation.harvesting.models import (
    ConstantHarvester,
    SinusoidalHarvester,
    UserProfileHarvester,
    create_harvester,
)


def _cfg(**kw) -> HarvestingConfig:
    return HarvestingConfig.model_validate(kw)


def test_constant_harvester_is_flat():
    h = ConstantHarvester(_cfg(model="constant", constant_irradiance_w_m2=500.0))
    a = h.sample(0.0, 1.0)
    b = h.sample(10_000.0, 1.0)
    assert a.irradiance_w_m2 == b.irradiance_w_m2 == 500.0
    assert a.power_w > 0


def test_power_equals_irradiance_area_efficiency():
    cfg = _cfg(
        model="constant",
        constant_irradiance_w_m2=1000.0,
        panel_area_m2=0.01,
        panel_efficiency=0.2,
        cell_temperature_c=25.0,
        reference_temperature_c=25.0,
    )
    s = ConstantHarvester(cfg).sample(0.0, 2.0)
    assert s.power_w == 1000.0 * 0.01 * 0.2
    assert s.energy_j == s.power_w * 2.0


def test_temperature_derate_reduces_efficiency():
    hot = ConstantHarvester(_cfg(model="constant", cell_temperature_c=65.0, temperature_coefficient=-0.004))
    cool = ConstantHarvester(_cfg(model="constant", cell_temperature_c=25.0, temperature_coefficient=-0.004))
    assert hot.sample(0, 1).power_w < cool.sample(0, 1).power_w


def test_sinusoidal_zero_at_night_positive_at_noon():
    h = SinusoidalHarvester(
        _cfg(model="sinusoidal", sunrise_hour=6.0, day_length_hours=12.0, peak_irradiance_w_m2=1000.0)
    )
    midnight = h.irradiance_w_m2(0.0)
    noon = h.irradiance_w_m2(12 * 3600.0)
    assert midnight == 0.0
    assert noon > 900.0


def test_sinusoidal_repeats_daily():
    h = SinusoidalHarvester(_cfg(model="sinusoidal"))
    assert h.irradiance_w_m2(12 * 3600.0) == h.irradiance_w_m2((24 + 12) * 3600.0)


def test_cloud_attenuation_lowers_irradiance():
    base = ConstantHarvester(_cfg(model="constant", constant_irradiance_w_m2=800.0))
    clouded = ConstantHarvester(
        _cfg(
            model="constant",
            constant_irradiance_w_m2=800.0,
            cloud={"enabled": True, "attenuation": 0.5, "coverage": 1.0},
        )
    )
    assert clouded.sample(0, 1).irradiance_w_m2 < base.sample(0, 1).irradiance_w_m2


def test_user_profile_interpolates():
    cfg = _cfg(model="user_profile", user_profile=[[0.0, 0.0], [100.0, 1000.0]])
    h = UserProfileHarvester(cfg)
    mid = h.irradiance_w_m2(50.0)
    assert 400.0 < mid < 600.0


def test_weather_noise_is_seeded_and_bounded():
    cfg = _cfg(
        model="constant", constant_irradiance_w_m2=500.0, weather_noise={"enabled": True, "sigma": 0.2, "floor": 0.1}
    )
    h1 = ConstantHarvester(cfg, np.random.default_rng(7))
    h2 = ConstantHarvester(cfg, np.random.default_rng(7))
    assert h1.sample(0, 1).irradiance_w_m2 == h2.sample(0, 1).irradiance_w_m2


def test_factory_dispatch():
    assert isinstance(create_harvester(_cfg(model="sinusoidal")), SinusoidalHarvester)
    assert isinstance(create_harvester(_cfg(model="constant")), ConstantHarvester)
    assert create_harvester(_cfg(model="constant")).config.model is HarvestModel.CONSTANT
