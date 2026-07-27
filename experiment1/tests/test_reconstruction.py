from __future__ import annotations

import numpy as np
import pytest

from experiment1.config import (
    ECCConfig,
    ECCName,
    Experiment1Config,
    HelperDataConfig,
    KeyDerivationAlgorithm,
    KeyDerivationConfig,
)
from experiment1.enrollment import HelperDataGenerator, build_ecc
from experiment1.models import CaptureMetadata, EnrollmentMetadata, EnrollmentResult, RawCapture
from experiment1.reconstruction import KeyDerivation, ReconstructionEngine


def _capture(bits: np.ndarray, board: str = "node01", index: int = 0) -> RawCapture:
    return RawCapture(
        bits=bits.astype(np.uint8),
        metadata=CaptureMetadata(board=board, device_id="TESTDEV", capture_index=index, bit_length=bits.size),
    )


@pytest.mark.parametrize(
    ("algorithm", "expected_len"),
    [(KeyDerivationAlgorithm.SHA256, 32), (KeyDerivationAlgorithm.SHA3_256, 32), (KeyDerivationAlgorithm.BLAKE2S, 32)],
)
def test_key_derivation_length(algorithm: KeyDerivationAlgorithm, expected_len: int) -> None:
    kd = KeyDerivation(KeyDerivationConfig(algorithm=algorithm, key_length_bits=expected_len * 8))
    key = kd.derive(np.array([1, 0, 1, 1, 0, 0, 0, 1], dtype=np.uint8))
    assert len(key) == expected_len


def test_key_derivation_is_deterministic() -> None:
    kd = KeyDerivation(KeyDerivationConfig())
    bits = np.array([1, 0, 1, 0, 1, 0, 1, 0], dtype=np.uint8)
    assert kd.derive(bits) == kd.derive(bits.copy())


def test_key_derivation_different_bits_differ() -> None:
    kd = KeyDerivation(KeyDerivationConfig())
    a = np.array([1, 0, 1, 0], dtype=np.uint8)
    b = np.array([0, 0, 1, 0], dtype=np.uint8)
    assert kd.derive(a) != kd.derive(b)


def test_key_derivation_rejects_length_exceeding_digest() -> None:
    kd = KeyDerivation(KeyDerivationConfig(algorithm=KeyDerivationAlgorithm.SHA256, key_length_bits=512))
    with pytest.raises(ValueError, match="exceeds"):
        kd.derive(np.array([1, 0, 1, 0], dtype=np.uint8))


def _build_helper_and_reference(bit_length: int = 256, secret_length_bits: int = 16, repetition_factor: int = 5):
    ecc_cfg = ECCConfig(
        name=ECCName.REPETITION, repetition_factor=repetition_factor, secret_length_bits=secret_length_bits
    )
    cfg = Experiment1Config(
        bit_length=bit_length, ecc=ecc_cfg, helper_data=HelperDataConfig(reliability_mask_threshold=0.0)
    )
    ecc = build_ecc(ecc_cfg)

    rng = np.random.default_rng(7)
    reference_bits = rng.integers(0, 2, size=bit_length, dtype=np.uint8)

    enrollment = EnrollmentResult(
        reference_bits=reference_bits,
        agreement_fraction=np.ones(bit_length),
        confidence=np.ones(bit_length),
        reliability_mask=np.ones(bit_length, dtype=bool),
        metadata=EnrollmentMetadata(board="node01", capture_count=10, bit_length=bit_length, majority_threshold=0.5),
    )

    generator = HelperDataGenerator(cfg)
    helper, secret_bits = generator.generate(enrollment, rng=np.random.default_rng(11))
    return ecc, helper, secret_bits, reference_bits


def test_reconstruction_succeeds_with_no_noise() -> None:
    ecc, helper, secret_bits, reference_bits = _build_helper_and_reference()
    key_derivation = KeyDerivation(KeyDerivationConfig())
    engine = ReconstructionEngine(ecc, key_derivation)

    capture = _capture(reference_bits.copy())
    result = engine.reconstruct(capture, helper)

    assert result.success
    assert result.residual_errors == 0
    assert result.device_key is not None
    assert result.recovered_secret is not None
    assert list(result.recovered_secret) == list(secret_bits)


def test_reconstruction_recovers_from_small_noise() -> None:
    ecc, helper, secret_bits, reference_bits = _build_helper_and_reference(repetition_factor=5)
    key_derivation = KeyDerivation(KeyDerivationConfig())
    engine = ReconstructionEngine(ecc, key_derivation)

    noisy = reference_bits.copy()
    noisy[0] = 1 - noisy[0]  # flip one bit -- well within repetition_factor=5's correction radius
    capture = _capture(noisy)
    result = engine.reconstruct(capture, helper)

    assert result.success
    assert result.device_key is not None


def test_reconstruction_fails_with_excessive_noise() -> None:
    ecc, helper, secret_bits, reference_bits = _build_helper_and_reference(repetition_factor=3)
    key_derivation = KeyDerivation(KeyDerivationConfig())
    engine = ReconstructionEngine(ecc, key_derivation)

    rng = np.random.default_rng(99)
    noisy = rng.integers(0, 2, size=reference_bits.size, dtype=np.uint8)  # essentially random / unrelated
    capture = _capture(noisy)
    result = engine.reconstruct(capture, helper)

    assert not result.success
    assert result.device_key is None
    assert "warning" in result.diagnostics


def test_reconstruction_rejects_mismatched_ecc() -> None:
    ecc, helper, _secret_bits, reference_bits = _build_helper_and_reference()
    other_ecc = build_ecc(ECCConfig(name=ECCName.BCH, secret_length_bits=16))
    engine = ReconstructionEngine(other_ecc, KeyDerivation(KeyDerivationConfig()))
    capture = _capture(reference_bits.copy())
    with pytest.raises(ValueError, match="helper data was generated with ECC"):
        engine.reconstruct(capture, helper)


def test_reconstruction_rejects_undersized_capture() -> None:
    ecc, helper, _secret_bits, reference_bits = _build_helper_and_reference()
    engine = ReconstructionEngine(ecc, KeyDerivation(KeyDerivationConfig()))
    small_capture = _capture(reference_bits[:5])
    with pytest.raises(ValueError, match="smaller than"):
        engine.reconstruct(small_capture, helper)
