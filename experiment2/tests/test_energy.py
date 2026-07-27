from __future__ import annotations

import pytest

from experiment2.energy import EnergyIntegrator, IdleBaseline, IdleEnergyCalculator
from experiment2.models import EnergySample


def _sample(t: float, voltage: float, current: float) -> EnergySample:
    return EnergySample(timestamp=t, voltage_v=voltage, current_a=current)


def test_energy_sample_derives_power_when_not_given() -> None:
    sample = EnergySample(timestamp=0.0, voltage_v=3.0, current_a=0.01)
    assert sample.power_w == pytest.approx(0.03)


def test_energy_sample_respects_explicit_power() -> None:
    sample = EnergySample(timestamp=0.0, voltage_v=3.0, current_a=0.01, power_w=0.5)
    assert sample.power_w == 0.5


def test_integrate_constant_power_over_one_second() -> None:
    # P = V * I = 2W constant for 1 second -> E = 2J.
    samples = [_sample(0.0, 2.0, 1.0), _sample(1.0, 2.0, 1.0)]
    result = EnergyIntegrator.integrate(samples)
    assert result.energy_j == pytest.approx(2.0)
    assert result.energy_uj == pytest.approx(2.0e6)


def test_integrate_trapezoidal_ramp() -> None:
    # P ramps linearly from 0W to 2W over 1s -> trapezoidal area = 0.5*(0+2)*1 = 1J.
    samples = [_sample(0.0, 1.0, 0.0), _sample(1.0, 1.0, 2.0)]
    result = EnergyIntegrator.integrate(samples)
    assert result.energy_j == pytest.approx(1.0)


def test_integrate_handles_out_of_order_timestamps() -> None:
    samples = [_sample(1.0, 2.0, 1.0), _sample(0.0, 2.0, 1.0)]
    result = EnergyIntegrator.integrate(samples)
    assert result.energy_j == pytest.approx(2.0)


def test_integrate_multi_segment_sums_each_interval() -> None:
    samples = [_sample(0.0, 2.0, 1.0), _sample(1.0, 2.0, 1.0), _sample(2.0, 4.0, 1.0)]
    result = EnergyIntegrator.integrate(samples)
    # segment 1: 2W over 1s = 2J; segment 2: (2+4)/2=3W over 1s = 3J.
    assert result.energy_j == pytest.approx(5.0)


def test_integrate_fewer_than_two_samples_is_zero() -> None:
    assert EnergyIntegrator.integrate([]).energy_j == 0.0
    assert EnergyIntegrator.integrate([_sample(0.0, 3.0, 0.01)]).energy_j == 0.0


def test_integrate_ignores_duplicate_timestamps() -> None:
    samples = [_sample(0.0, 2.0, 1.0), _sample(0.0, 2.0, 1.0), _sample(1.0, 2.0, 1.0)]
    result = EnergyIntegrator.integrate(samples)
    assert result.energy_j == pytest.approx(2.0)


def test_mean_power_voltage_current() -> None:
    samples = [_sample(0.0, 3.0, 0.01), _sample(1.0, 3.0, 0.03)]
    assert EnergyIntegrator.mean_power_w(samples) == pytest.approx((0.03 + 0.09) / 2)
    assert EnergyIntegrator.mean_voltage_v(samples) == pytest.approx(3.0)
    assert EnergyIntegrator.mean_current_a(samples) == pytest.approx(0.02)


def test_mean_power_empty_is_zero() -> None:
    assert EnergyIntegrator.mean_power_w([]) == 0.0
    assert EnergyIntegrator.mean_voltage_v([]) == 0.0
    assert EnergyIntegrator.mean_current_a([]) == 0.0


def test_idle_energy_calculator_from_samples() -> None:
    samples = [_sample(0.0, 3.3, 0.004), _sample(1.0, 3.3, 0.004)]
    calc = IdleEnergyCalculator.from_samples(samples)
    assert calc.baseline.power_w == pytest.approx(3.3 * 0.004)
    assert calc.baseline.n_samples == 2


def test_idle_energy_calculator_corrects_raw_energy() -> None:
    calc = IdleEnergyCalculator(IdleBaseline(power_w=0.01, n_samples=10))
    # raw energy of 0.05J over 1s with 0.01W idle power -> idle contributes 0.01J.
    corrected = calc.corrected_energy_j(raw_energy_j=0.05, duration_s=1.0)
    assert corrected == pytest.approx(0.04)


def test_idle_energy_calculator_floors_at_zero() -> None:
    calc = IdleEnergyCalculator(IdleBaseline(power_w=1.0, n_samples=10))
    corrected = calc.corrected_energy_j(raw_energy_j=0.01, duration_s=1.0)
    assert corrected == 0.0
