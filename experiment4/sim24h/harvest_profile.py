"""Deterministic 24h solar-irradiance profile for the 24h simulation.

Six named bands from the brief (00:00-05:00 very low, 05:00-08:00
increasing, 08:00-16:00 peak, 16:00-19:00 declining, 19:00-24:00 minimal),
expressed as ``(time_s, irradiance_w_m2)`` breakpoints for
:class:`energy_simulation.harvesting.models.UserProfileHarvester`, which
piecewise-linearly interpolates between them and wraps every 24h -- no
randomness, per the brief ("Do NOT generate random harvesting. Use a
deterministic profile."). Swapping in measured irradiance later is just
switching ``HarvestingConfig.model`` to ``HarvestModel.MEASURED`` and
pointing ``irradiance_csv_path`` at a real trace; nothing downstream of
:func:`energy_simulation.harvesting.models.create_harvester` needs to change.
"""

from __future__ import annotations

_SECONDS_PER_HOUR = 3600.0

#: (hour, irradiance_w_m2) -- converted to seconds by DEFAULT_SOLAR_BREAKPOINTS.
#: Night true-zero (no ambient contribution -- this is a solar profile, not
#: a diffuse-light model), rising through a "05:00-08:00 increasing" ramp to
#: an "08:00-16:00 peak harvest" plateau, then symmetric decline into a
#: "19:00-24:00 minimal harvest" near-zero tail.
_HOURLY_BREAKPOINTS: list[tuple[float, float]] = [
    (0.0, 0.0),  # 00:00-05:00 very low (night)
    (5.0, 0.0),
    (6.0, 150.0),  # 05:00-08:00 increasing
    (7.0, 450.0),
    (8.0, 750.0),  # 08:00-16:00 peak harvest
    (10.0, 900.0),
    (12.0, 950.0),
    (14.0, 900.0),
    (16.0, 750.0),  # 16:00-19:00 declining
    (17.0, 450.0),
    (18.0, 150.0),
    (19.0, 5.0),  # 19:00-24:00 minimal harvest
    (24.0, 0.0),
]

DEFAULT_SOLAR_BREAKPOINTS: list[tuple[float, float]] = [
    (hour * _SECONDS_PER_HOUR, irradiance) for hour, irradiance in _HOURLY_BREAKPOINTS
]

_BAND_LABELS: list[tuple[float, float, str]] = [
    (0.0, 5.0, "very low (night)"),
    (5.0, 8.0, "increasing"),
    (8.0, 16.0, "peak harvest"),
    (16.0, 19.0, "declining"),
    (19.0, 24.0, "minimal harvest"),
]


def hour_band(hour: float) -> str:
    """Human-readable label for the solar band ``hour`` (0..24) falls in --
    used only for report text, never for the actual irradiance computation
    (that's :class:`~energy_simulation.harvesting.models.UserProfileHarvester`,
    driven by :data:`DEFAULT_SOLAR_BREAKPOINTS` directly)."""
    wrapped = hour % 24.0
    for start, end, label in _BAND_LABELS:
        if start <= wrapped < end:
            return label
    return _BAND_LABELS[-1][2]
