"""Optional band-pass filtering (Phase F2).

Applied identically to the I and Q rails via a zero-phase (``sosfiltfilt``)
Butterworth band-pass — safe for a complex baseband signal since the filter
coefficients are real.
"""

from __future__ import annotations

import numpy as np
from scipy.signal import butter, sosfiltfilt


def bandpass_filter(
    samples: np.ndarray, sample_rate_hz: float, low_hz: float, high_hz: float, order: int = 4
) -> np.ndarray:
    nyquist = sample_rate_hz / 2.0
    low = max(low_hz / nyquist, 1e-6)
    high = min(high_hz / nyquist, 1.0 - 1e-6)
    if low >= high:
        raise ValueError(f"low_hz ({low_hz}) must be < high_hz ({high_hz}) within the Nyquist band")

    sos = butter(order, [low, high], btype="bandpass", output="sos")
    i_filtered = sosfiltfilt(sos, samples.real)
    q_filtered = sosfiltfilt(sos, samples.imag)
    return (i_filtered + 1j * q_filtered).astype(np.complex64)
