"""Common interface every ECC backend must implement.

Keeping this abstract lets :mod:`puf_simulation.helper_data.generator` and
:mod:`puf_simulation.reconstruction.engine` be written once against
``ECCCode`` and never change when a backend is swapped or upgraded (e.g.
repetition code -> BCH once a real decoder is wired in).
"""

from __future__ import annotations

from abc import ABC, abstractmethod

import numpy as np


class ECCCode(ABC):
    """Encodes a ``secret_length_bits``-bit secret into a longer codeword,
    and decodes a (possibly noisy) codeword back to the secret, correcting
    a bounded number of bit errors.
    """

    name: str

    def __init__(self, secret_length_bits: int) -> None:
        self.secret_length_bits = secret_length_bits

    @property
    @abstractmethod
    def codeword_length_bits(self) -> int: ...

    @abstractmethod
    def encode(self, secret_bits: np.ndarray) -> np.ndarray:
        """``secret_bits`` -> codeword, both 0/1 ``uint8`` arrays."""

    @abstractmethod
    def decode(self, received_bits: np.ndarray) -> np.ndarray:
        """Noisy codeword -> best-effort recovered secret (0/1 ``uint8``)."""

    def params(self) -> dict[str, object]:
        return {"secret_length_bits": self.secret_length_bits, "codeword_length_bits": self.codeword_length_bits}
