"""Energy detection (Phase F3) — locates candidate burst regions above the noise floor."""

from __future__ import annotations

import numpy as np


def sliding_energy(samples: np.ndarray, window_samples: int) -> np.ndarray:
    """Moving-average power, same length as ``samples`` (edge-padded)."""
    power = np.abs(samples) ** 2
    kernel = np.ones(window_samples, dtype=np.float64) / window_samples
    return np.convolve(power, kernel, mode="same")


def detect_energy_regions(
    samples: np.ndarray,
    window_samples: int,
    threshold_db_above_noise: float,
    noise_floor: float,
) -> list[tuple[int, int]]:
    """Contiguous ``[start, end)`` index ranges where the sliding energy exceeds the threshold."""
    threshold = noise_floor * 10.0 ** (threshold_db_above_noise / 10.0)
    energy = sliding_energy(samples, max(1, window_samples))
    above = energy > threshold

    regions: list[tuple[int, int]] = []
    start: int | None = None
    for n, is_above in enumerate(above):
        if is_above and start is None:
            start = n
        elif not is_above and start is not None:
            regions.append((start, n))
            start = None
    if start is not None:
        regions.append((start, len(above)))
    return regions
