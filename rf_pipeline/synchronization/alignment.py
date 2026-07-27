"""Generic cross-correlation alignment (Phase F3) — align one burst to a reference burst/template."""

from __future__ import annotations

import numpy as np


def cross_correlate(samples: np.ndarray, reference: np.ndarray) -> np.ndarray:
    """Full complex cross-correlation, ``samples`` against ``reference``."""
    return np.correlate(samples, reference, mode="full")


def align_to_reference(samples: np.ndarray, reference: np.ndarray) -> tuple[int, np.ndarray]:
    """Return ``(offset, aligned_samples)`` maximizing correlation with ``reference``.

    ``offset`` is the shift applied to ``samples`` (positive: reference
    starts ``offset`` samples into ``samples``); ``aligned_samples`` is
    ``samples`` sliced/rotated so it lines up with ``reference`` in length
    and phase reference (best effort — truncates to the overlap region).
    """
    correlation = cross_correlate(samples, reference)
    peak = int(np.argmax(np.abs(correlation)))
    offset = peak - (reference.shape[0] - 1)

    if offset >= 0:
        aligned = samples[offset : offset + reference.shape[0]]
    else:
        aligned = samples[: reference.shape[0] + offset]
    return offset, aligned
