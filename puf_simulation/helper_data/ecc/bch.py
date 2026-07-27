"""Placeholder BCH backend.

BCH codes are the typical choice for real SRAM-PUF fuzzy extractors (used
by, e.g., NXP/Intrinsic ID implementations) because they correct more
errors per parity bit than a repetition code. This class exposes the same
:class:`~puf_simulation.helper_data.ecc.base.ECCCode` interface --
``codeword_length_bits`` is computed from a conservative placeholder rate
so callers can size helper data and reliable-bit budgets today -- but
``encode``/``decode`` intentionally raise ``NotImplementedError`` until a
real BCH implementation (e.g. via ``galois`` or the firmware's own C
decoder over a shared test vector) is wired in. Swapping this in for
:class:`~puf_simulation.helper_data.ecc.repetition.RepetitionCode` requires
no changes outside :mod:`puf_simulation.helper_data.ecc`.
"""

from __future__ import annotations

import numpy as np

from puf_simulation.helper_data.ecc.base import ECCCode

# Placeholder rate ~0.5, comparable to a BCH(255,131,t=18)-class code;
# replace with the exact (n, k, t) of the chosen real code.
_PLACEHOLDER_RATE = 0.5


class BCHCode(ECCCode):
    name = "bch"

    def __init__(self, secret_length_bits: int, code_rate: float = _PLACEHOLDER_RATE) -> None:
        super().__init__(secret_length_bits)
        self.code_rate = code_rate

    @property
    def codeword_length_bits(self) -> int:
        return int(round(self.secret_length_bits / self.code_rate))

    def encode(self, secret_bits: np.ndarray) -> np.ndarray:
        raise NotImplementedError(
            "BCHCode is a placeholder interface (Phase D5); plug in a real BCH "
            "encoder (e.g. via the `galois` package) before using it for reconstruction."
        )

    def decode(self, received_bits: np.ndarray) -> np.ndarray:
        raise NotImplementedError(
            "BCHCode is a placeholder interface (Phase D5); plug in a real BCH "
            "decoder before using it for reconstruction."
        )
