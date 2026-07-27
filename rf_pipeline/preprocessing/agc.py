"""Automatic gain control (Phase F2) — one-pole envelope-follower AGC."""

from __future__ import annotations

import numpy as np


def apply_agc(samples: np.ndarray, target_rms: float, attack: float, release: float) -> np.ndarray:
    """Normalize local RMS toward ``target_rms`` with independent attack/release rates.

    ``attack``/``release`` are one-pole filter coefficients in (0, 1]; larger
    values track amplitude changes faster.
    """
    magnitude = np.abs(samples)
    envelope = np.empty_like(magnitude)
    envelope[0] = magnitude[0] if magnitude.shape[0] else 0.0
    for n in range(1, magnitude.shape[0]):
        rate = attack if magnitude[n] > envelope[n - 1] else release
        envelope[n] = envelope[n - 1] + rate * (magnitude[n] - envelope[n - 1])

    envelope = np.maximum(envelope, 1e-9)
    gain = target_rms / envelope
    return (samples * gain).astype(np.complex64)
