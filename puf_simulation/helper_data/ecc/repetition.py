"""A repetition code: each secret bit repeated ``repetition_factor`` times,
decoded by per-block majority vote. Corrects up to
``floor((repetition_factor - 1) / 2)`` bit errors per block. Simple, fully
implemented, and used as the default backend and as the reference
implementation the placeholder backends will eventually match in interface.
"""

from __future__ import annotations

import numpy as np

from puf_simulation.helper_data.ecc.base import ECCCode


class RepetitionCode(ECCCode):
    name = "repetition"

    def __init__(self, secret_length_bits: int, repetition_factor: int = 5) -> None:
        if repetition_factor < 1 or repetition_factor % 2 == 0:
            raise ValueError(f"repetition_factor must be a positive odd integer, got {repetition_factor}")
        super().__init__(secret_length_bits)
        self.repetition_factor = repetition_factor

    @property
    def codeword_length_bits(self) -> int:
        return self.secret_length_bits * self.repetition_factor

    @property
    def max_correctable_errors_per_block(self) -> int:
        return (self.repetition_factor - 1) // 2

    def encode(self, secret_bits: np.ndarray) -> np.ndarray:
        self._check_length(secret_bits, self.secret_length_bits, "secret_bits")
        return np.repeat(secret_bits.astype(np.uint8), self.repetition_factor)

    def decode(self, received_bits: np.ndarray) -> np.ndarray:
        self._check_length(received_bits, self.codeword_length_bits, "received_bits")
        blocks = received_bits.astype(np.uint8).reshape(self.secret_length_bits, self.repetition_factor)
        return (blocks.sum(axis=1) > self.repetition_factor // 2).astype(np.uint8)

    @staticmethod
    def _check_length(bits: np.ndarray, expected: int, label: str) -> None:
        if bits.size != expected:
            raise ValueError(f"{label} must have length {expected}, got {bits.size}")

    def params(self) -> dict[str, object]:
        return {**super().params(), "repetition_factor": self.repetition_factor}
