"""Placeholder Reed-Solomon backend.

Same role as :mod:`puf_simulation.helper_data.ecc.bch`: exposes the
:class:`~puf_simulation.helper_data.ecc.base.ECCCode` interface with a
placeholder ``codeword_length_bits`` so pipeline sizing can be validated
today, but ``encode``/``decode`` raise ``NotImplementedError`` until a real
RS implementation (operating over GF(2^m) symbols rather than raw bits) is
integrated -- likely via ``reedsolo`` or a symbol-domain wrapper matching
whatever RS variant the firmware ultimately uses.
"""

from __future__ import annotations

import numpy as np

from puf_simulation.helper_data.ecc.base import ECCCode

_PLACEHOLDER_RATE = 0.5


class ReedSolomonCode(ECCCode):
    name = "reed_solomon"

    def __init__(self, secret_length_bits: int, code_rate: float = _PLACEHOLDER_RATE, symbol_bits: int = 8) -> None:
        super().__init__(secret_length_bits)
        self.code_rate = code_rate
        self.symbol_bits = symbol_bits

    @property
    def codeword_length_bits(self) -> int:
        return int(round(self.secret_length_bits / self.code_rate))

    def encode(self, secret_bits: np.ndarray) -> np.ndarray:
        raise NotImplementedError(
            "ReedSolomonCode is a placeholder interface (Phase D5); plug in a real "
            "symbol-domain RS encoder (e.g. via `reedsolo`) before using it for reconstruction."
        )

    def decode(self, received_bits: np.ndarray) -> np.ndarray:
        raise NotImplementedError(
            "ReedSolomonCode is a placeholder interface (Phase D5); plug in a real "
            "RS decoder before using it for reconstruction."
        )

    def params(self) -> dict[str, object]:
        return {**super().params(), "symbol_bits": self.symbol_bits}
