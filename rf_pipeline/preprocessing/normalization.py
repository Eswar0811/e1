"""Amplitude normalization (Phase F2)."""

from __future__ import annotations

import numpy as np

from rf_pipeline.config.schema import NormalizationMethod


def normalize(samples: np.ndarray, method: NormalizationMethod) -> np.ndarray:
    if method == NormalizationMethod.NONE:
        return samples.astype(np.complex64)

    if method == NormalizationMethod.UNIT_ENERGY:
        rms = np.sqrt(np.mean(np.abs(samples) ** 2))
        if rms < 1e-20:
            return samples.astype(np.complex64)
        return (samples / rms).astype(np.complex64)

    if method == NormalizationMethod.MINMAX:
        peak = np.max(np.abs(samples))
        if peak < 1e-20:
            return samples.astype(np.complex64)
        return (samples / peak).astype(np.complex64)

    if method == NormalizationMethod.ZSCORE:
        i, q = samples.real, samples.imag
        i_std, q_std = np.std(i), np.std(q)
        i_norm = (i - np.mean(i)) / i_std if i_std > 1e-20 else i - np.mean(i)
        q_norm = (q - np.mean(q)) / q_std if q_std > 1e-20 else q - np.mean(q)
        return (i_norm + 1j * q_norm).astype(np.complex64)

    raise ValueError(f"unknown normalization method {method!r}")
