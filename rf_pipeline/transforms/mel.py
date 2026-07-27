"""Optional mel-scale filterbank (Phase F4).

Standalone (no librosa/torchaudio dependency): builds a triangular
filterbank with the standard HTK mel formula and applies it to a power
spectrogram. Since the input is complex baseband (not a real passband
signal), frequencies are folded by absolute value before mapping to the mel
scale — positive and negative offsets from DC are treated symmetrically.
"""

from __future__ import annotations

import numpy as np


def hz_to_mel(hz: np.ndarray | float) -> np.ndarray:
    return 2595.0 * np.log10(1.0 + np.asarray(hz) / 700.0)


def mel_to_hz(mel: np.ndarray | float) -> np.ndarray:
    return 700.0 * (10.0 ** (np.asarray(mel) / 2595.0) - 1.0)


def mel_filterbank(freqs_hz: np.ndarray, n_mels: int, fmin_hz: float, fmax_hz: float) -> np.ndarray:
    """``(n_mels, len(freqs_hz))`` triangular filterbank matrix, freqs folded by ``abs()`` first."""
    folded = np.abs(freqs_hz)
    mel_min, mel_max = hz_to_mel(fmin_hz), hz_to_mel(fmax_hz)
    mel_points = np.linspace(mel_min, mel_max, n_mels + 2)
    hz_points = mel_to_hz(mel_points)

    filterbank = np.zeros((n_mels, folded.shape[0]), dtype=np.float32)
    for m in range(1, n_mels + 1):
        left, center, right = hz_points[m - 1], hz_points[m], hz_points[m + 1]
        rising = (folded - left) / max(center - left, 1e-12)
        falling = (right - folded) / max(right - center, 1e-12)
        filterbank[m - 1] = np.clip(np.minimum(rising, falling), 0.0, None)
    return filterbank


def apply_mel_filterbank(
    power_spectrogram: np.ndarray, freqs_hz: np.ndarray, n_mels: int, fmin_hz: float, fmax_hz: float
) -> np.ndarray:
    """``(n_fft, num_frames)`` power spectrogram -> ``(n_mels, num_frames)`` mel spectrogram."""
    filterbank = mel_filterbank(freqs_hz, n_mels, fmin_hz, fmax_hz)
    return (filterbank @ power_spectrogram).astype(np.float32)
