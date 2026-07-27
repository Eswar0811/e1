"""Phase D4 -- helper-data generation (code-offset fuzzy extractor).

Standard code-offset construction: a fresh random ``secret`` is ECC-encoded
into a codeword, then XORed with the device's reference bits at a fixed set
of reliable cell positions to produce ``helper_bits``. Neither the secret
nor the reference bits are stored -- only ``helper_bits``, the reliable
``positions``, and a SHA-256 checksum of the secret (used only to *verify*
a reconstruction, never to recover the secret from the checksum). This
mirrors what firmware would persist to NVS after enrollment.
"""

from __future__ import annotations

import hashlib

import numpy as np

from puf_simulation.core.math_utils import bits_to_bytes
from puf_simulation.core.models import EnrollmentResult, HelperData
from puf_simulation.helper_data.ecc.base import ECCCode


class InsufficientReliableBitsError(RuntimeError):
    """Raised when enrollment didn't yield enough reliable cells for the ECC's codeword."""


class HelperDataGenerator:
    def __init__(self, ecc: ECCCode) -> None:
        self.ecc = ecc

    def generate(self, enrollment: EnrollmentResult, rng: np.random.Generator) -> tuple[HelperData, np.ndarray]:
        """Returns ``(helper_data, secret_bits)``. ``secret_bits`` is the only
        sensitive output -- callers should pass it straight to
        :mod:`puf_simulation.crypto` and not persist it.
        """
        needed = self.ecc.codeword_length_bits
        reliable_positions = np.flatnonzero(enrollment.reliability_mask)
        if reliable_positions.size < needed:
            raise InsufficientReliableBitsError(
                f"ECC codeword needs {needed} reliable bits, enrollment only produced {reliable_positions.size} "
                f"(lower reliability_mask_threshold, increase boot_count, or pick a lower-rate ECC)"
            )
        positions = reliable_positions[:needed].astype(np.uint32)
        reference_bits = enrollment.reference_response[positions]

        secret_bits = rng.integers(0, 2, size=self.ecc.secret_length_bits, dtype=np.uint8)
        codeword = self.ecc.encode(secret_bits)
        helper_bits = np.bitwise_xor(codeword, reference_bits).astype(np.uint8)
        checksum = hashlib.sha256(bits_to_bytes(secret_bits)).digest()

        helper = HelperData(
            positions=positions,
            helper_bits=helper_bits,
            secret_checksum=checksum,
            secret_length_bits=self.ecc.secret_length_bits,
            codeword_length_bits=self.ecc.codeword_length_bits,
            ecc_name=self.ecc.name,
            ecc_params=self.ecc.params(),
            metadata=enrollment.metadata,
        )
        return helper, secret_bits
