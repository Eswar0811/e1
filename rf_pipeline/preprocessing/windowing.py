"""Windowing (Phase F2) — used ahead of stages sensitive to edge discontinuities."""

from __future__ import annotations

import numpy as np
from scipy.signal import windows

from rf_pipeline.config.schema import WindowFunction

_WINDOWS = {
    WindowFunction.HANN: windows.hann,
    WindowFunction.HAMMING: windows.hamming,
    WindowFunction.BLACKMAN: windows.blackman,
}


def window_function(window: WindowFunction, length: int) -> np.ndarray:
    if window == WindowFunction.RECTANGULAR:
        return np.ones(length, dtype=np.float64)
    return _WINDOWS[window](length, sym=False)


def apply_window(samples: np.ndarray, window: WindowFunction) -> np.ndarray:
    return (samples * window_function(window, samples.shape[0])).astype(np.complex64)
