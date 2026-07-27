"""Blind IQ amplitude/phase imbalance correction (Phase F2).

Gram-Schmidt-based estimator: the I branch is taken as the phase reference,
the correlated component of Q along I is removed, then Q's gain is
re-normalized to match I's. This needs no training preamble, only enough
samples for the second-order statistics to be stable.
"""

from __future__ import annotations

import numpy as np


def correct_iq_imbalance(samples: np.ndarray) -> np.ndarray:
    i, q = samples.real.astype(np.float64), samples.imag.astype(np.float64)

    i_power = np.mean(i * i)
    if i_power < 1e-20:
        return samples.astype(np.complex64)

    rho = np.mean(i * q) / i_power
    q_orth = q - rho * i

    q_orth_std = np.std(q_orth)
    i_std = np.std(i)
    if q_orth_std < 1e-20:
        return samples.astype(np.complex64)

    q_corrected = q_orth * (i_std / q_orth_std)
    return (i + 1j * q_corrected).astype(np.complex64)
