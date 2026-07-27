"""Phase E1 -- solar energy harvesting models.

Every model implements the :class:`HarvesterModel` interface and converts an
*irradiance profile* (W/m^2 as a function of time) into harvested electrical
power and energy through a shared panel model:

    P_elec(t) = irradiance(t) * area * efficiency(T_cell)
    efficiency(T) = eta_nominal * (1 + temp_coeff * (T_cell - T_ref))

Only the ``irradiance(t)`` term differs between models, so swapping a synthetic
day/night curve for a measured CSV trace changes nothing downstream -- the same
:class:`~energy_simulation.core.models.HarvestSample` stream reaches storage.
"""

from __future__ import annotations

from pathlib import Path
from typing import Protocol

import numpy as np

from energy_simulation.config.loader import resolve_path
from energy_simulation.config.schema import HarvestingConfig, HarvestModel
from energy_simulation.core.math_utils import clamp
from energy_simulation.core.models import HarvestSample

_SECONDS_PER_HOUR = 3600.0
_SECONDS_PER_DAY = 86400.0


class HarvesterModel(Protocol):
    """Common interface: give me a time, I give you the harvested sample."""

    def irradiance_w_m2(self, t_s: float) -> float: ...

    def sample(self, t_s: float, dt_s: float) -> HarvestSample: ...


class _BaseHarvester:
    """Shares the panel/temperature model; subclasses supply ``irradiance``."""

    def __init__(self, config: HarvestingConfig, rng: np.random.Generator | None = None) -> None:
        self.config = config
        self._rng = rng or np.random.default_rng(0)

    def _panel_efficiency(self) -> float:
        derate = 1.0 + self.config.temperature_coefficient * (
            self.config.cell_temperature_c - self.config.reference_temperature_c
        )
        return clamp(self.config.panel_efficiency * derate, 0.0, 1.0)

    def _apply_weather(self, irradiance: float) -> float:
        cfg = self.config
        if cfg.cloud.enabled:
            irradiance *= 1.0 - cfg.cloud.attenuation * cfg.cloud.coverage
        if cfg.weather_noise.enabled and cfg.weather_noise.sigma > 0:
            multiplier = float(self._rng.lognormal(mean=0.0, sigma=cfg.weather_noise.sigma))
            multiplier = max(cfg.weather_noise.floor, multiplier)
            irradiance *= multiplier
        return max(0.0, irradiance)

    def irradiance_w_m2(self, t_s: float) -> float:  # pragma: no cover - overridden
        raise NotImplementedError

    def sample(self, t_s: float, dt_s: float) -> HarvestSample:
        irradiance = self._apply_weather(self.irradiance_w_m2(t_s))
        efficiency = self._panel_efficiency()
        power_w = irradiance * self.config.panel_area_m2 * efficiency
        return HarvestSample(
            t_s=t_s,
            irradiance_w_m2=irradiance,
            power_w=power_w,
            energy_j=power_w * dt_s,
            efficiency=efficiency,
        )


class ConstantHarvester(_BaseHarvester):
    """Fixed irradiance -- e.g. a bench light or an indoor deployment."""

    def irradiance_w_m2(self, t_s: float) -> float:
        return self.config.constant_irradiance_w_m2


class SinusoidalHarvester(_BaseHarvester):
    """Half-sine day / zero night cycle repeating every 24 h.

    Irradiance rises from 0 at ``sunrise_hour``, peaks at solar noon
    (sunrise + day_length/2), and returns to 0 at sunset; it is 0 overnight.
    """

    def irradiance_w_m2(self, t_s: float) -> float:
        cfg = self.config
        hour = (t_s / _SECONDS_PER_HOUR) % 24.0
        sunset = cfg.sunrise_hour + cfg.day_length_hours
        if not (cfg.sunrise_hour <= hour < sunset):
            return 0.0
        phase = (hour - cfg.sunrise_hour) / cfg.day_length_hours  # 0..1 across the day
        return cfg.peak_irradiance_w_m2 * float(np.sin(np.pi * phase))


class _InterpolatedHarvester(_BaseHarvester):
    """Piecewise-linear interpolation over (time_s, irradiance) breakpoints,
    wrapping modulo the profile's total span so it tiles indefinitely.
    """

    def __init__(
        self, config: HarvestingConfig, times: np.ndarray, values: np.ndarray, rng: np.random.Generator | None = None
    ) -> None:
        super().__init__(config, rng)
        order = np.argsort(times)
        self._times = np.asarray(times, dtype=np.float64)[order]
        self._values = np.asarray(values, dtype=np.float64)[order]
        if self._times.size < 2:
            raise ValueError("interpolated harvester needs >= 2 breakpoints")
        self._span = float(self._times[-1] - self._times[0]) or _SECONDS_PER_DAY

    def irradiance_w_m2(self, t_s: float) -> float:
        wrapped = self._times[0] + ((t_s - self._times[0]) % self._span)
        return float(np.interp(wrapped, self._times, self._values))


class MeasuredHarvester(_InterpolatedHarvester):
    """Interpolates a measured irradiance CSV (columns: time_s, irradiance_w_m2).

    This is the drop-in point for real solar-panel data: replace the CSV and
    nothing else in the pipeline changes.
    """

    def __init__(self, config: HarvestingConfig, rng: np.random.Generator | None = None) -> None:
        if not config.irradiance_csv_path:
            raise ValueError("MeasuredHarvester requires harvesting.irradiance_csv_path")
        path = resolve_path(Path(config.irradiance_csv_path))
        data = np.genfromtxt(path, delimiter=",", names=True)
        times = np.asarray(data["time_s"], dtype=np.float64)
        values = np.asarray(data["irradiance_w_m2"], dtype=np.float64)
        super().__init__(config, times, values, rng)


class UserProfileHarvester(_InterpolatedHarvester):
    """Interpolates user-defined ``[(time_s, irradiance), ...]`` breakpoints."""

    def __init__(self, config: HarvestingConfig, rng: np.random.Generator | None = None) -> None:
        pairs = np.asarray(config.user_profile, dtype=np.float64)
        super().__init__(config, pairs[:, 0], pairs[:, 1], rng)


def create_harvester(config: HarvestingConfig, rng: np.random.Generator | None = None) -> HarvesterModel:
    """Factory: build the harvester selected by ``config.model``."""
    match config.model:
        case HarvestModel.CONSTANT:
            return ConstantHarvester(config, rng)
        case HarvestModel.SINUSOIDAL:
            return SinusoidalHarvester(config, rng)
        case HarvestModel.MEASURED:
            return MeasuredHarvester(config, rng)
        case HarvestModel.USER_PROFILE:
            return UserProfileHarvester(config, rng)
    raise ValueError(f"unknown harvesting model: {config.model}")  # pragma: no cover - exhaustive match
