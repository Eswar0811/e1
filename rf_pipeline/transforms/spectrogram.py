"""Spectrogram representations derived from a complex STFT (Phase F4)."""

from __future__ import annotations

import numpy as np

from rf_pipeline.config.schema import SpectrogramMode, TransformConfig
from rf_pipeline.transforms.stft import compute_stft

_LOG_EPS = 1e-12


def spectrogram_from_stft(zxx: np.ndarray, mode: SpectrogramMode) -> np.ndarray:
    if mode == SpectrogramMode.MAGNITUDE:
        return np.abs(zxx).astype(np.float32)
    if mode == SpectrogramMode.POWER:
        return (np.abs(zxx) ** 2).astype(np.float32)
    if mode == SpectrogramMode.LOG:
        return (20.0 * np.log10(np.abs(zxx) + _LOG_EPS)).astype(np.float32)
    if mode == SpectrogramMode.PHASE:
        return np.angle(zxx).astype(np.float32)
    raise ValueError(f"unknown spectrogram mode {mode!r}")


def compute_spectrogram(samples: np.ndarray, config: TransformConfig) -> np.ndarray:
    """``samples -> (n_fft, num_frames)`` real-valued spectrogram per ``config.spectrogram_mode``."""
    _freqs, _times, zxx = compute_stft(samples, config.stft)
    return spectrogram_from_stft(zxx, config.spectrogram_mode)
