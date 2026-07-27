from __future__ import annotations

import numpy as np
import pytest

from puf_simulation.config.schema import ECCConfig
from puf_simulation.helper_data.ecc import create_ecc
from puf_simulation.helper_data.ecc.bch import BCHCode
from puf_simulation.helper_data.ecc.reed_solomon import ReedSolomonCode
from puf_simulation.helper_data.ecc.repetition import RepetitionCode


def test_repetition_encode_decode_no_errors():
    ecc = RepetitionCode(secret_length_bits=16, repetition_factor=5)
    secret = np.random.default_rng(0).integers(0, 2, 16, dtype=np.uint8)
    assert (ecc.decode(ecc.encode(secret)) == secret).all()


def test_repetition_corrects_up_to_capacity():
    ecc = RepetitionCode(secret_length_bits=8, repetition_factor=5)  # corrects 2 errors/block
    secret = np.random.default_rng(1).integers(0, 2, 8, dtype=np.uint8)
    codeword = ecc.encode(secret)
    noisy = codeword.copy()
    noisy[0] ^= 1
    noisy[1] ^= 1  # 2 errors in block 0, within capacity
    assert (ecc.decode(noisy) == secret).all()


def test_repetition_fails_beyond_capacity():
    ecc = RepetitionCode(secret_length_bits=8, repetition_factor=5)
    secret = np.zeros(8, dtype=np.uint8)
    codeword = ecc.encode(secret)
    noisy = codeword.copy()
    noisy[0:3] ^= 1  # 3 errors in block 0 -- exceeds capacity of 2, majority flips
    decoded = ecc.decode(noisy)
    assert decoded[0] != secret[0]


def test_repetition_rejects_even_factor():
    with pytest.raises(ValueError):
        RepetitionCode(secret_length_bits=8, repetition_factor=4)


def test_repetition_rejects_wrong_length_input():
    ecc = RepetitionCode(secret_length_bits=8, repetition_factor=3)
    with pytest.raises(ValueError):
        ecc.encode(np.zeros(7, dtype=np.uint8))


@pytest.mark.parametrize("cls", [BCHCode, ReedSolomonCode])
def test_placeholder_backends_expose_lengths_but_refuse_to_encode(cls):
    code = cls(secret_length_bits=64)
    assert code.codeword_length_bits > code.secret_length_bits
    with pytest.raises(NotImplementedError):
        code.encode(np.zeros(64, dtype=np.uint8))
    with pytest.raises(NotImplementedError):
        code.decode(np.zeros(code.codeword_length_bits, dtype=np.uint8))


def test_create_ecc_factory_dispatches_by_name():
    assert isinstance(create_ecc(ECCConfig(name="repetition")), RepetitionCode)
    assert isinstance(create_ecc(ECCConfig(name="bch")), BCHCode)
    assert isinstance(create_ecc(ECCConfig(name="reed_solomon")), ReedSolomonCode)
