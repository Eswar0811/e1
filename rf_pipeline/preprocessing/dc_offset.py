"""DC offset removal (Phase F2)."""

from __future__ import annotations

import numpy as np


def remove_dc_offset(samples: np.ndarray) -> np.ndarray:
    """Subtract the mean I/Q value — cancels receiver/ADC DC bias."""
    return (samples - np.mean(samples)).astype(np.complex64)
