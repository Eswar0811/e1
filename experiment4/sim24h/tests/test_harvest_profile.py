from __future__ import annotations

from experiment4.sim24h.harvest_profile import DEFAULT_SOLAR_BREAKPOINTS, hour_band


def test_breakpoints_are_time_ordered_and_span_24h():
    times = [t for t, _ in DEFAULT_SOLAR_BREAKPOINTS]
    assert times == sorted(times)
    assert times[0] == 0.0
    assert times[-1] == 24.0 * 3600.0


def test_breakpoints_are_nonnegative_irradiance():
    assert all(irradiance >= 0.0 for _, irradiance in DEFAULT_SOLAR_BREAKPOINTS)


def test_night_is_true_zero():
    values_by_hour = {t / 3600.0: v for t, v in DEFAULT_SOLAR_BREAKPOINTS}
    assert values_by_hour[0.0] == 0.0
    assert values_by_hour[5.0] == 0.0


def test_peak_is_the_maximum():
    values_by_hour = {t / 3600.0: v for t, v in DEFAULT_SOLAR_BREAKPOINTS}
    assert values_by_hour[12.0] == max(v for _, v in DEFAULT_SOLAR_BREAKPOINTS)


def test_hour_band_labels():
    assert hour_band(2.0) == "very low (night)"
    assert hour_band(6.5) == "increasing"
    assert hour_band(12.0) == "peak harvest"
    assert hour_band(17.0) == "declining"
    assert hour_band(21.0) == "minimal harvest"
    assert hour_band(26.0) == hour_band(2.0)  # wraps modulo 24
