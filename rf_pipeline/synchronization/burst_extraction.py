"""Packet boundary refinement, padding, and sample trimming (Phase F3)."""

from __future__ import annotations

import numpy as np


def extract_bursts(
    samples: np.ndarray,
    regions: list[tuple[int, int]],
    pre_padding_samples: int,
    post_padding_samples: int,
    min_burst_samples: int,
    max_burst_samples: int,
) -> list[tuple[int, int, np.ndarray]]:
    """Pad each ``(start, end)`` region, clip to signal bounds, and slice out the samples.

    Returns ``(start, end, burst_samples)`` tuples — the (clipped) index
    range is kept alongside the samples so callers can trace back to the
    original recording (e.g. to score against ground-truth burst bounds).
    Regions shorter than ``min_burst_samples`` after padding are dropped;
    regions longer than ``max_burst_samples`` are truncated from the start.
    """
    bursts: list[tuple[int, int, np.ndarray]] = []
    n = samples.shape[0]
    for start, end in regions:
        padded_start = max(0, start - pre_padding_samples)
        padded_end = min(n, end + post_padding_samples)
        length = padded_end - padded_start
        if length < min_burst_samples:
            continue
        if length > max_burst_samples:
            padded_end = padded_start + max_burst_samples
        bursts.append((padded_start, padded_end, samples[padded_start:padded_end].copy()))
    return bursts
