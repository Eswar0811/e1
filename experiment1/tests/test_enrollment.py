from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from experiment1.config import ECCConfig, ECCName, Experiment1Config, HelperDataConfig
from experiment1.enrollment import (
    EnrollmentEngine,
    HelperDataGenerator,
    InsufficientReliableBitsError,
    build_ecc,
)
from experiment1.models import CaptureMetadata, RawCapture


def _capture(bits: list[int], board: str = "node01", index: int = 0) -> RawCapture:
    return RawCapture(
        bits=np.array(bits, dtype=np.uint8),
        metadata=CaptureMetadata(board=board, device_id="TESTDEV", capture_index=index, bit_length=len(bits)),
    )


def test_enroll_requires_at_least_one_capture() -> None:
    engine = EnrollmentEngine(Experiment1Config())
    with pytest.raises(ValueError, match="at least one capture"):
        engine.enroll([])


def test_enroll_rejects_mismatched_bit_lengths() -> None:
    engine = EnrollmentEngine(Experiment1Config())
    captures = [_capture([0, 1, 0]), _capture([0, 1, 0, 1])]
    with pytest.raises(ValueError, match="bit-length mismatch"):
        engine.enroll(captures)


def test_enroll_majority_vote_is_correct() -> None:
    # bit 0: always 0 (stable). bit 1: always 1 (stable). bit 2: 2/3 ones (majority 1, low confidence).
    captures = [
        _capture([0, 1, 1], index=0),
        _capture([0, 1, 1], index=1),
        _capture([0, 1, 0], index=2),
    ]
    engine = EnrollmentEngine(Experiment1Config())
    result = engine.enroll(captures, board="node01")

    assert list(result.reference_bits) == [0, 1, 1]
    assert result.agreement_fraction[0] == pytest.approx(1.0)
    assert result.agreement_fraction[1] == pytest.approx(1.0)
    assert result.agreement_fraction[2] == pytest.approx(2 / 3)
    assert result.confidence[0] == pytest.approx(1.0)
    assert result.confidence[2] == pytest.approx(2 * abs(2 / 3 - 0.5))
    assert result.metadata.board == "node01"
    assert result.metadata.capture_count == 3


def test_enroll_reliability_mask_uses_configured_threshold() -> None:
    cfg = Experiment1Config(helper_data=HelperDataConfig(reliability_mask_threshold=0.99))
    captures = [_capture([0, 1], index=0), _capture([0, 1], index=1), _capture([1, 1], index=2)]
    engine = EnrollmentEngine(cfg)
    result = engine.enroll(captures)
    # bit 0: 2/3 agreement -> confidence 2*|2/3-0.5| = 1/3 < 0.99 -> unreliable.
    # bit 1: always 1 -> confidence 1.0 >= 0.99 -> reliable.
    assert not result.reliability_mask[0]
    assert result.reliability_mask[1]


def test_enroll_save_and_load_roundtrip(tmp_path: Path) -> None:
    captures = [_capture([0, 1, 1, 0], index=i) for i in range(5)]
    engine = EnrollmentEngine(Experiment1Config())
    result = engine.enroll(captures)

    bin_path, csv_path = EnrollmentEngine.save(result, tmp_path)
    assert bin_path.exists()
    assert csv_path.exists()

    reloaded = EnrollmentEngine.load_reference(csv_path, result.metadata)
    assert list(reloaded.reference_bits) == list(result.reference_bits)
    assert reloaded.agreement_fraction == pytest.approx(result.agreement_fraction)
    assert list(reloaded.reliability_mask) == list(result.reliability_mask)


@pytest.mark.parametrize("name", [ECCName.REPETITION, ECCName.BCH, ECCName.REED_SOLOMON])
def test_build_ecc_constructs_every_backend(name: ECCName) -> None:
    ecc = build_ecc(ECCConfig(name=name, secret_length_bits=16))
    assert ecc.secret_length_bits == 16
    assert ecc.codeword_length_bits > 0


def test_build_ecc_placeholders_raise_on_use() -> None:
    ecc = build_ecc(ECCConfig(name=ECCName.BCH, secret_length_bits=16))
    with pytest.raises(NotImplementedError):
        ecc.encode(np.zeros(16, dtype=np.uint8))


def test_helper_data_generator_roundtrip(tmp_path: Path) -> None:
    cfg = Experiment1Config(
        bit_length=256,
        ecc=ECCConfig(name=ECCName.REPETITION, repetition_factor=5, secret_length_bits=16),
        helper_data=HelperDataConfig(reliability_mask_threshold=0.5),
    )
    rng = np.random.default_rng(0)
    # All bits fully stable (confidence 1.0) across captures -> all reliable.
    captures = [_capture(list(rng.integers(0, 2, size=256)), index=i) for i in range(3)]
    # Force every capture identical so every bit is maximally reliable.
    captures = [_capture(list(captures[0].bits), index=i) for i in range(3)]

    enrollment = EnrollmentEngine(cfg).enroll(captures)
    generator = HelperDataGenerator(cfg)
    helper, secret_bits = generator.generate(enrollment, rng=np.random.default_rng(1))

    assert secret_bits.size == 16
    assert helper.ecc_name == "repetition"
    assert helper.board == enrollment.metadata.board

    path = HelperDataGenerator.save(helper, tmp_path)
    assert path.exists()
    reloaded = HelperDataGenerator.load(path)
    assert list(reloaded.positions) == list(helper.positions)
    assert list(reloaded.helper_bits) == list(helper.helper_bits)
    assert reloaded.secret_checksum == helper.secret_checksum
    assert reloaded.ecc_name == helper.ecc_name


def test_helper_data_generator_raises_when_not_enough_reliable_bits() -> None:
    cfg = Experiment1Config(
        bit_length=16,
        ecc=ECCConfig(name=ECCName.REPETITION, repetition_factor=5, secret_length_bits=16),
        helper_data=HelperDataConfig(reliability_mask_threshold=0.999),
    )
    # Alternate captures so nothing reaches the (near-1.0) reliability bar.
    captures = [_capture([i % 2] * 16, index=i) for i in range(4)]
    enrollment = EnrollmentEngine(cfg).enroll(captures)
    generator = HelperDataGenerator(cfg)
    with pytest.raises(InsufficientReliableBitsError):
        generator.generate(enrollment)
