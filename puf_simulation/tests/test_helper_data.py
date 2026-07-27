from __future__ import annotations

import numpy as np
import pytest

from puf_simulation.helper_data.ecc import create_ecc
from puf_simulation.helper_data.ecc.repetition import RepetitionCode
from puf_simulation.helper_data.generator import HelperDataGenerator, InsufficientReliableBitsError


def test_generate_produces_expected_shapes(enrollment_result, ecc_config):
    ecc = create_ecc(ecc_config)
    helper, secret = HelperDataGenerator(ecc).generate(enrollment_result, np.random.default_rng(0))
    assert helper.positions.size == ecc.codeword_length_bits
    assert helper.helper_bits.size == ecc.codeword_length_bits
    assert secret.size == ecc.secret_length_bits
    assert len(helper.secret_checksum) == 32  # SHA-256


def test_generate_uses_only_reliable_positions(enrollment_result, ecc_config):
    ecc = create_ecc(ecc_config)
    helper, _ = HelperDataGenerator(ecc).generate(enrollment_result, np.random.default_rng(0))
    assert enrollment_result.reliability_mask[helper.positions].all()


def test_generate_is_deterministic_given_same_rng_seed(enrollment_result, ecc_config):
    ecc = create_ecc(ecc_config)
    helper_a, secret_a = HelperDataGenerator(ecc).generate(enrollment_result, np.random.default_rng(42))
    helper_b, secret_b = HelperDataGenerator(ecc).generate(enrollment_result, np.random.default_rng(42))
    assert (secret_a == secret_b).all()
    assert (helper_a.helper_bits == helper_b.helper_bits).all()


def test_insufficient_reliable_bits_raises(enrollment_result):
    huge_ecc = RepetitionCode(secret_length_bits=10_000, repetition_factor=3)
    with pytest.raises(InsufficientReliableBitsError):
        HelperDataGenerator(huge_ecc).generate(enrollment_result, np.random.default_rng(0))


def test_helper_secret_recoverable_via_checksum(enrollment_result, ecc_config):
    import hashlib

    from puf_simulation.core.math_utils import bits_to_bytes

    ecc = create_ecc(ecc_config)
    helper, secret = HelperDataGenerator(ecc).generate(enrollment_result, np.random.default_rng(0))
    assert hashlib.sha256(bits_to_bytes(secret)).digest() == helper.secret_checksum
