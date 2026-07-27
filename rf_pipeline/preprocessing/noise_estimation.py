"""Noise floor estimation (Phase F2).

Uses the median of a Welch power spectral density estimate as a robust
noise-floor estimator (median is insensitive to the signal's own energy
occupying a minority of bins, unlike the mean).
"""

from __future__ import annotations

import numpy as np
from scipy.signal import welch


def estimate_noise_floor(samples: np.ndarray, sample_rate_hz: float, nperseg: int = 256) -> float:
    """Robust estimate of average noise power per sample (same units as ``mean(|x|**2)``).

    Welch's PSD is power *density* (per Hz): by Parseval, ``mean(psd) * fs``
    recovers total signal power, so ``median(psd) * fs`` recovers the
    noise-floor power while staying robust to the signal's own energy
    occupying a minority of frequency bins (median vs. mean).
    """
    nperseg = min(nperseg, samples.shape[0])
    if nperseg < 8:
        return float(np.mean(np.abs(samples) ** 2))
    _freqs, psd = welch(samples, fs=sample_rate_hz, nperseg=nperseg, return_onesided=False)
    return float(np.median(psd) * sample_rate_hz)


def estimate_snr_db(samples: np.ndarray, sample_rate_hz: float, nperseg: int = 256) -> float:
    total_power = float(np.mean(np.abs(samples) ** 2))
    noise_power = estimate_noise_floor(samples, sample_rate_hz, nperseg)
    signal_power = max(total_power - noise_power, 1e-20)
    return float(10.0 * np.log10(signal_power / max(noise_power, 1e-20)))
