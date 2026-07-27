"""Experiment 2 -- power-to-energy integration and idle-power correction.

:class:`EnergyIntegrator` turns a time-ordered stream of instantaneous
voltage/current/power samples -- however they were produced, whether
:class:`experiment2.logger.INA219Logger` running in ``simulation.enabled:
true`` mode or streamed from a real INA219 over serial -- into a total
energy figure via trapezoidal integration.
:class:`IdleEnergyCalculator` then subtracts the steady-state idle-loop
draw so a primitive's reported energy is its own marginal cost, not the
MCU's baseline housekeeping power.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from statistics import fmean

from experiment2.models import EnergySample


@dataclass(slots=True)
class EnergyIntegrationResult:
    """Total energy over one integration window, in both common units."""

    energy_j: float

    @property
    def energy_uj(self) -> float:
        return self.energy_j * 1e6


class EnergyIntegrator:
    """Stateless trapezoidal power integration over :class:`EnergySample` streams."""

    @staticmethod
    def integrate(samples: Sequence[EnergySample]) -> EnergyIntegrationResult:
        """``E = sum_i 0.5 * (P_i + P_{i+1}) * (t_{i+1} - t_i)``.

        Fewer than two samples carries no interval to integrate over, so the
        result is ``0.0`` rather than an error -- callers may legitimately
        pass a single-instant read.
        """
        if len(samples) < 2:
            return EnergyIntegrationResult(energy_j=0.0)
        ordered = sorted(samples, key=lambda s: s.timestamp)
        energy_j = 0.0
        for prev, curr in zip(ordered, ordered[1:]):
            dt = curr.timestamp - prev.timestamp
            if dt <= 0:
                continue  # duplicate/out-of-order timestamps contribute no energy
            energy_j += 0.5 * (prev.power_w + curr.power_w) * dt
        return EnergyIntegrationResult(energy_j=energy_j)

    @staticmethod
    def mean_power_w(samples: Sequence[EnergySample]) -> float:
        if not samples:
            return 0.0
        return fmean(s.power_w for s in samples)

    @staticmethod
    def mean_voltage_v(samples: Sequence[EnergySample]) -> float:
        if not samples:
            return 0.0
        return fmean(s.voltage_v for s in samples)

    @staticmethod
    def mean_current_a(samples: Sequence[EnergySample]) -> float:
        if not samples:
            return 0.0
        return fmean(s.current_a for s in samples)


@dataclass(slots=True)
class IdleBaseline:
    """Steady-state idle-loop power draw, measured once per benchmark run."""

    power_w: float
    n_samples: int


class IdleEnergyCalculator:
    """Subtracts the idle-loop baseline power from a primitive's raw energy.

    A primitive's raw INA219 (or simulated) trace includes the MCU's normal
    housekeeping draw for however long the operation took, in addition to the
    marginal cost of the operation itself. Subtracting ``idle_power_w *
    duration_s`` isolates that marginal cost -- the number that is actually
    comparable across primitives of different duration.
    """

    def __init__(self, baseline: IdleBaseline) -> None:
        self.baseline = baseline

    @classmethod
    def from_samples(cls, samples: Sequence[EnergySample]) -> IdleEnergyCalculator:
        """Derive the baseline from an idle-loop sample trace."""
        power = EnergyIntegrator.mean_power_w(samples)
        return cls(IdleBaseline(power_w=power, n_samples=len(samples)))

    def corrected_energy_j(self, raw_energy_j: float, duration_s: float) -> float:
        """Primitive energy minus what the idle loop would have drawn over
        the same ``duration_s`` -- floored at zero (never a negative "cost")."""
        idle_energy_j = self.baseline.power_w * duration_s
        return max(0.0, raw_energy_j - idle_energy_j)
