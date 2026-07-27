from __future__ import annotations

import numpy as np
import pytest

from puf_simulation.core.models import SRAMImage
from puf_simulation.helper_data.ecc import create_ecc
from puf_simulation.helper_data.generator import HelperDataGenerator
from puf_simulation.reconstruction.engine import ReconstructionEngine


@pytest.fixture
def enrolled(generator, enrollment_result, ecc_config):
    ecc = create_ecc(ecc_config)
    helper, secret = HelperDataGenerator(ecc).generate(enrollment_result, np.random.default_rng(11))
    return generator, ecc, helper, secret


def test_reconstruct_succeeds_on_fresh_boot(enrolled):
    generator, ecc, helper, secret = enrolled
    noisy = generator.generate_boot(500)
    result = ReconstructionEngine(ecc).reconstruct(noisy, helper)
    assert result.success
    assert (result.recovered_secret == secret).all()
    assert result.residual_errors_post_ecc == 0


def test_reconstruct_fails_under_heavy_injected_noise(enrolled):
    generator, ecc, helper, secret = enrolled
    noisy_bits = generator.generate_boot(501).bits.copy()
    blocks = helper.positions.reshape(-1, ecc.repetition_factor)
    rng = np.random.default_rng(2)
    for block in blocks:
        flip_count = min(3, block.size)
        idx = rng.choice(block, size=flip_count, replace=False)
        noisy_bits[idx] ^= 1
    noisy = SRAMImage(
        bits=noisy_bits, memory_size_bytes=helper.metadata.memory_size_bytes, boot_index=501, seed=helper.metadata.seed
    )
    result = ReconstructionEngine(ecc).reconstruct(noisy, helper)
    assert not result.success
    assert result.recovered_secret is None
    assert result.diagnostics["checksum_match"] is False


def test_reconstruct_rejects_mismatched_ecc(enrolled):
    generator, ecc, helper, secret = enrolled
    from puf_simulation.helper_data.ecc.bch import BCHCode

    wrong_ecc = BCHCode(secret_length_bits=ecc.secret_length_bits)  # different .name than "repetition"
    noisy = generator.generate_boot(502)
    with pytest.raises(ValueError):
        ReconstructionEngine(wrong_ecc).reconstruct(noisy, helper)
