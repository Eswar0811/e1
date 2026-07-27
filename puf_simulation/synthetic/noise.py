"""Environmental sensitivity model (temperature/voltage/aging) and
injectable noise profiles (random flips, burst errors) used both by the
synthetic generator's default per-boot noise and by Monte Carlo noise
sweeps (Phase D8).
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from puf_simulation.config.schema import EnvironmentModelConfig


def temperature_multiplier(temperature_c: float, config: EnvironmentModelConfig) -> float:
    """Flip-probability multiplier from deviation off the nominal temperature."""
    return 1.0 + config.temperature_coefficient * abs(temperature_c - config.nominal_temperature_c)


def voltage_multiplier(voltage_v: float, config: EnvironmentModelConfig) -> float:
    """Flip-probability multiplier from deviation off the nominal supply voltage.

    Under-volting SRAM increases metastability and thus flip probability;
    modeled symmetrically for simplicity (over-volting also stresses cells).
    """
    return 1.0 + config.voltage_coefficient * abs(voltage_v - config.nominal_voltage_v)


def aging_bias_bonus(aging_cycles: int, config: EnvironmentModelConfig) -> float:
    """Extra |bias| magnitude from NBTI-style aging (cells slowly stabilize).

    Saturates at ``max_aging_bias_bonus`` so flip probability never reaches
    zero, matching the literature's observation that aging improves but
    never eliminates SRAM PUF instability.
    """
    raw = config.aging_bias_drift_per_kcycle * (aging_cycles / 1000.0)
    return min(raw, config.max_aging_bias_bonus)


def effective_flip_probability(
    base_flip_probability: np.ndarray,
    *,
    temperature_c: float,
    voltage_v: float,
    aging_cycles: int,
    config: EnvironmentModelConfig,
) -> np.ndarray:
    """Combine base per-cell flip probability with environmental effects."""
    multiplier = temperature_multiplier(temperature_c, config) * voltage_multiplier(voltage_v, config)
    aging_relief = 1.0 - min(aging_bias_bonus(aging_cycles, config) / max(config.max_aging_bias_bonus, 1e-9), 1.0) * 0.5
    p = base_flip_probability * multiplier * aging_relief
    return np.clip(p, 0.0, 0.5)


@dataclass(slots=True)
class NoiseProfile:
    """User-defined noise injected on top of the intrinsic per-cell model.

    ``random_flip_prob`` is a uniform extra bit-flip probability applied to
    every cell (independent of its intrinsic stability); ``burst_error_*``
    injects contiguous runs of flipped bits, modeling localized disturbances
    (e.g. voltage droop during a specific SRAM read/write burst).
    """

    random_flip_prob: float = 0.0
    burst_error_prob: float = 0.0
    burst_length_range: tuple[int, int] = (4, 16)
    burst_count_range: tuple[int, int] = (1, 3)

    def apply(self, bits: np.ndarray, rng: np.random.Generator) -> np.ndarray:
        out = bits.copy()
        if self.random_flip_prob > 0:
            flips = rng.random(out.size) < self.random_flip_prob
            out ^= flips.astype(np.uint8)
        if self.burst_error_prob > 0 and rng.random() < self.burst_error_prob:
            num_bursts = int(rng.integers(self.burst_count_range[0], self.burst_count_range[1] + 1))
            for _ in range(num_bursts):
                length = int(rng.integers(self.burst_length_range[0], self.burst_length_range[1] + 1))
                length = min(length, out.size)
                start = int(rng.integers(0, out.size - length + 1))
                out[start : start + length] ^= 1
        return out
