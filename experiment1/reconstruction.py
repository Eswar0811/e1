"""Experiment 1 -- reconstruction: recovers the enrolled secret and derives
the device key from a fresh (noisy) capture, given the published helper data.

Standard code-offset fuzzy-extractor reconstruction -- the same
construction ``puf_simulation.reconstruction.engine.ReconstructionEngine``
implements, rewritten here against Experiment 1's own real-hardware-oriented
:class:`~experiment1.models.HelperData`/:class:`~experiment1.models.RawCapture`
types instead of importing puf_simulation's simulation-specific dataclasses.
The error-correcting code itself is never reimplemented: ``ecc.encode()``/
``ecc.decode()`` come from :func:`experiment1.enrollment.build_ecc`
(-> ``puf_simulation.helper_data.ecc``).

:class:`KeyDerivation` hashes the ECC-*recovered* secret (not the raw noisy
reference bits directly) into a fixed-length device key -- recovering the
same secret_bits from every sufficiently-clean fresh capture is exactly
what makes the derived key reproducible across boots despite SRAM noise;
hashing the raw reference directly would make the key change on almost
every capture, defeating the point of the fuzzy extractor.
"""

from __future__ import annotations

import hashlib
import logging
from collections.abc import Callable
from typing import Any

import numpy as np

from experiment1.config import KeyDerivationAlgorithm, KeyDerivationConfig
from experiment1.models import HelperData, RawCapture, ReconstructionResult
from puf_simulation.core.math_utils import bits_to_bytes, hamming_distance

logger = logging.getLogger(__name__)

_HASHERS: dict[KeyDerivationAlgorithm, Callable[[bytes], Any]] = {
    KeyDerivationAlgorithm.SHA256: hashlib.sha256,
    KeyDerivationAlgorithm.SHA3_256: hashlib.sha3_256,
    KeyDerivationAlgorithm.BLAKE2S: hashlib.blake2s,
}


class KeyDerivation:
    """Turns a bit array (normally the ECC-recovered secret) into a
    fixed-length device key via a configurable hash."""

    def __init__(self, config: KeyDerivationConfig) -> None:
        self.algorithm = config.algorithm
        self.key_length_bits = config.key_length_bits

    def derive(self, bits: np.ndarray) -> bytes:
        hasher_factory = _HASHERS[self.algorithm]
        digest = hasher_factory(bits_to_bytes(bits)).digest()
        length_bytes = self.key_length_bits // 8
        if length_bytes > len(digest):
            raise ValueError(
                f"key_length_bits={self.key_length_bits} exceeds {self.algorithm.value}'s "
                f"{len(digest) * 8}-bit digest -- choose a smaller key length or a longer hash"
            )
        return digest[:length_bytes]


class ReconstructionEngine:
    """Recovers the enrolled secret from a fresh capture + published helper data."""

    def __init__(self, ecc: Any, key_derivation: KeyDerivation, *, max_residual_errors_warn: int = 2) -> None:
        self.ecc = ecc
        self.key_derivation = key_derivation
        self.max_residual_errors_warn = max_residual_errors_warn

    def reconstruct(self, capture: RawCapture, helper: HelperData) -> ReconstructionResult:
        if helper.ecc_name != self.ecc.name:
            raise ValueError(
                f"helper data was generated with ECC {helper.ecc_name!r}, engine configured for {self.ecc.name!r}"
            )
        if capture.num_bits <= int(helper.positions.max()):
            raise ValueError("capture is smaller than the memory helper_data's positions were drawn from")

        noisy_bits = capture.bits[helper.positions]
        candidate_codeword = np.bitwise_xor(helper.helper_bits, noisy_bits).astype(np.uint8)

        recovered_secret = self.ecc.decode(candidate_codeword)
        re_encoded = self.ecc.encode(recovered_secret)
        # Errors between the noisy codeword and its ECC-corrected
        # re-encoding -- observable without ground truth, and how many bit
        # flips decode() effectively corrected en route to `recovered_secret`.
        errors_corrected = hamming_distance(candidate_codeword, re_encoded)

        checksum = hashlib.sha256(bits_to_bytes(recovered_secret)).digest()
        success = checksum == helper.secret_checksum
        confidence = 1.0 - (errors_corrected / max(helper.codeword_length_bits, 1))

        device_key = self.key_derivation.derive(recovered_secret) if success else None

        diagnostics: dict[str, object] = {
            "codeword_length_bits": helper.codeword_length_bits,
            "secret_length_bits": helper.secret_length_bits,
            "errors_corrected": errors_corrected,
            "checksum_match": success,
        }
        if success and errors_corrected > self.max_residual_errors_warn:
            diagnostics["warning"] = (
                f"checksum matched but decode corrected {errors_corrected} bit errors -- "
                "close to the ECC's correction limit"
            )
        if not success:
            diagnostics["warning"] = "checksum mismatch: recovered secret does not match the enrolled secret"

        return ReconstructionResult(
            board=capture.metadata.board,
            success=success,
            recovered_secret=recovered_secret if success else None,
            residual_errors=errors_corrected,
            confidence=max(0.0, min(1.0, confidence)),
            device_key=device_key,
            diagnostics=diagnostics,
        )
