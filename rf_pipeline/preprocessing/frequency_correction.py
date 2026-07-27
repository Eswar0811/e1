"""Coarse carrier frequency offset (CFO) estimation and correction (Phase F2).

Estimates the residual offset as the FFT bin with peak energy within a
``+/- max_search_ppm`` band around DC (relative to the RF center frequency)
and de-rotates the signal by it. Adequate for the coarse correction this
pipeline stage is meant to provide before synchronization/transforms; fine
carrier recovery is out of scope for a fingerprinting front end (the offset
itself is part of the fingerprint we *want* to observe downstream, so this
stage is disabled by default in ``preprocessing.yaml``).
"""

from __future__ import annotations

import numpy as np


def estimate_cfo_hz(
    samples: np.ndarray,
    sample_rate_hz: float,
    center_freq_hz: float,
    max_search_ppm: float,
    fft_size: int = 4096,
) -> float:
    n = min(fft_size, samples.shape[0])
    if n < 8:
        return 0.0
    windowed = samples[:n] * np.hanning(n)
    spectrum = np.fft.fftshift(np.fft.fft(windowed, n=n))
    freqs = np.fft.fftshift(np.fft.fftfreq(n, d=1.0 / sample_rate_hz))

    max_offset_hz = abs(max_search_ppm) * 1e-6 * max(center_freq_hz, 1.0)
    band = np.abs(freqs) <= max_offset_hz
    if not np.any(band):
        return 0.0

    magnitude = np.abs(spectrum)
    magnitude_band = np.where(band, magnitude, -np.inf)
    peak_index = int(np.argmax(magnitude_band))
    return float(freqs[peak_index])


def correct_frequency_offset(samples: np.ndarray, sample_rate_hz: float, cfo_hz: float) -> np.ndarray:
    if cfo_hz == 0.0:
        return samples.astype(np.complex64)
    t = np.arange(samples.shape[0]) / sample_rate_hz
    return (samples * np.exp(-1j * 2.0 * np.pi * cfo_hz * t)).astype(np.complex64)
