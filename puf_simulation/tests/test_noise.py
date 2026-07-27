from __future__ import annotations

import numpy as np

from puf_simulation.config.schema import EnvironmentModelConfig
from puf_simulation.synthetic.noise import (
    aging_bias_bonus,
    effective_flip_probability,
    temperature_multiplier,
    voltage_multiplier,
)


def test_temperature_multiplier_is_one_at_nominal():
    config = EnvironmentModelConfig()
    assert temperature_multiplier(config.nominal_temperature_c, config) == 1.0


def test_temperature_multiplier_grows_with_deviation():
    config = EnvironmentModelConfig()
    near = temperature_multiplier(config.nominal_temperature_c + 5, config)
    far = temperature_multiplier(config.nominal_temperature_c + 50, config)
    assert far > near > 1.0


def test_voltage_multiplier_symmetric_around_nominal():
    config = EnvironmentModelConfig()
    under = voltage_multiplier(config.nominal_voltage_v - 0.3, config)
    over = voltage_multiplier(config.nominal_voltage_v + 0.3, config)
    assert abs(under - over) < 1e-9


def test_aging_bonus_saturates():
    config = EnvironmentModelConfig()
    small = aging_bias_bonus(1_000, config)
    huge = aging_bias_bonus(10_000_000, config)
    assert small < huge <= config.max_aging_bias_bonus


def test_effective_flip_probability_clipped_to_valid_range():
    config = EnvironmentModelConfig()
    base = np.array([0.4, 0.01, 0.001])
    p = effective_flip_probability(base, temperature_c=200.0, voltage_v=10.0, aging_cycles=0, config=config)
    assert (p >= 0.0).all() and (p <= 0.5).all()
