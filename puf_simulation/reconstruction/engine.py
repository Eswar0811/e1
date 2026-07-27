"""Phase D6 -- the reconstruction engine.

Input: a noisy :class:`~puf_simulation.core.models.SRAMImage` (synthetic or,
eventually, a real ESP32 cold-boot capture) plus the
:class:`~puf_simulation.core.models.HelperData` published at enrollment.
Output: a :class:`~puf_simulation.core.models.ReconstructionResult`
reporting whether the original secret was recovered, with diagnostics.

Never has access to the enrolled reference response or secret -- success is
determined solely by comparing ``SHA-256(recovered_secret)`` against the
checksum stored in helper data, exactly as firmware would.
"""

from __future__ import annotations

import hashlib

import numpy as np

from puf_simulation.core.math_utils import bits_to_bytes, hamming_distance
from puf_simulation.core.models import HelperData, ReconstructionResult, SRAMImage
from puf_simulation.helper_data.ecc.base import ECCCode


class ReconstructionEngine:
    def __init__(self, ecc: ECCCode, *, max_residual_errors_warn: int = 2) -> None:
        self.ecc = ecc
        self.max_residual_errors_warn = max_residual_errors_warn

    def reconstruct(self, noisy_image: SRAMImage, helper: HelperData) -> ReconstructionResult:
        if helper.ecc_name != self.ecc.name:
            raise ValueError(
                f"helper data was generated with ECC {helper.ecc_name!r}, engine configured for {self.ecc.name!r}"
            )
        if noisy_image.num_bits < int(helper.positions.max()) + 1:
            raise ValueError("noisy_image is smaller than the memory helper_data's positions were drawn from")

        noisy_bits = noisy_image.bits[helper.positions]
        candidate_codeword = np.bitwise_xor(helper.helper_bits, noisy_bits).astype(np.uint8)

        recovered_secret = self.ecc.decode(candidate_codeword)
        re_encoded = self.ecc.encode(recovered_secret)
        # Errors between the noisy codeword and its ECC-corrected re-encoding --
        # observable without ground truth, and how many bit flips decode()
        # effectively corrected en route to `recovered_secret`.
        errors_corrected = hamming_distance(candidate_codeword, re_encoded)

        checksum = hashlib.sha256(bits_to_bytes(recovered_secret)).digest()
        success = checksum == helper.secret_checksum
        # True post-correction residual (vs the *actual* enrolled secret) is only
        # knowable when the checksum confirms exact recovery (residual == 0); on
        # failure, `errors_corrected` is reported as an unverified upper-bound
        # diagnostic, not a confirmed residual.
        residual_post_ecc = 0 if success else errors_corrected

        confidence = 1.0 - (errors_corrected / max(helper.codeword_length_bits, 1))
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
            success=success,
            recovered_secret=recovered_secret if success else None,
            residual_errors_pre_ecc=errors_corrected,
            residual_errors_post_ecc=residual_post_ecc,
            confidence=max(0.0, min(1.0, confidence)),
            diagnostics=diagnostics,
        )
