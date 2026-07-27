"""Short-Time Fourier Transform (Phase F4)."""

from __future__ import annotations

import numpy as np
from scipy.signal import ShortTimeFFT
from scipy.signal.windows import get_window

from rf_pipeline.config.schema import STFTConfig, WindowFunction

_SCIPY_WINDOW_NAMES = {
    WindowFunction.RECTANGULAR: "boxcar",
    WindowFunction.HANN: "hann",
    WindowFunction.HAMMING: "hamming",
    WindowFunction.BLACKMAN: "blackman",
}


def compute_stft(samples: np.ndarray, config: STFTConfig) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Complex STFT of a (generally complex-valued) baseband signal.

    Returns ``(freqs, times, Zxx)`` where ``Zxx`` has shape
    ``(config.n_fft, num_frames)``. Frequencies are two-sided (fftshift'd)
    since the input is complex baseband, not a real passband signal.
    """
    window = get_window(_SCIPY_WINDOW_NAMES[config.window], config.win_length, fftbins=True)
    hop = config.hop_length

    stft_op = ShortTimeFFT(win=window, hop=hop, fs=1.0, mfft=config.n_fft, fft_mode="centered")
    zxx = stft_op.stft(samples.astype(np.complex128))
    freqs = np.fft.fftshift(np.fft.fftfreq(config.n_fft))
    times = np.arange(zxx.shape[1]) * hop
    return freqs, times, zxx.astype(np.complex64)
