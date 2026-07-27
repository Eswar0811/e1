"""Preamble detection via normalized cross-correlation (Phase F3).

Off by default (``preamble_detection.enabled: false``) because the
synthetic generator and most raw RTL-SDR captures don't carry a known
preamble sequence to correlate against; enable it once a real protocol's
preamble is available (e.g. by supplying ``preamble_reference`` from the
protocol's known symbol sequence, GFSK-modulated the same way the
transmitter would).
"""

from __future__ import annotations

import numpy as np


def correlate_preamble(samples: np.ndarray, preamble_reference: np.ndarray) -> np.ndarray:
    """Normalized cross-correlation magnitude of ``samples`` against ``preamble_reference``.

    Output index ``k`` is the correlation for the reference aligned starting
    at sample ``k`` of ``samples`` (``"valid"`` mode — no correlation is
    reported past the point the whole reference no longer fits).
    """
    ref_energy = np.sqrt(np.sum(np.abs(preamble_reference) ** 2))
    if ref_energy < 1e-20 or samples.shape[0] < preamble_reference.shape[0]:
        return np.zeros(max(0, samples.shape[0] - preamble_reference.shape[0] + 1))

    raw = np.correlate(samples, preamble_reference, mode="valid")
    window_energy = np.sqrt(np.convolve(np.abs(samples) ** 2, np.ones(preamble_reference.shape[0]), mode="valid"))
    denom = np.maximum(window_energy * ref_energy, 1e-20)
    return np.abs(raw) / denom


def find_preamble_start(samples: np.ndarray, preamble_reference: np.ndarray, threshold: float) -> int | None:
    """Index of the strongest correlation peak, or ``None`` if it never clears ``threshold``."""
    correlation = correlate_preamble(samples, preamble_reference)
    if correlation.size == 0:
        return None
    peak_index = int(np.argmax(correlation))
    if correlation[peak_index] < threshold:
        return None
    return peak_index
