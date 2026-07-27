from __future__ import annotations

import numpy as np
import pytest

from puf_simulation.enrollment.export import export_npz, load_npz


def test_enroll_reference_mostly_matches_ideal(generator, enrollment_engine):
    enrollment = enrollment_engine.enroll(generator)
    ideal = generator.generate_ideal_image()
    mismatches = int((enrollment.reference_response != ideal.bits).sum())
    # A handful of weak/unstable cells may vote against their ideal bias; the
    # vast majority should still agree.
    assert mismatches < 0.1 * enrollment.num_bits


def test_enroll_reliable_bit_count_matches_mask(generator, enrollment_engine):
    enrollment = enrollment_engine.enroll(generator)
    assert enrollment.metadata.reliable_bit_count == int(enrollment.reliability_mask.sum())
    assert enrollment.metadata.reliable_bit_count > 0


def test_enroll_is_reproducible(synthetic_config, enrollment_engine):
    from puf_simulation.synthetic.generator import SRAMGenerator

    gen_a = SRAMGenerator(synthetic_config)
    gen_b = SRAMGenerator(synthetic_config)
    result_a = enrollment_engine.enroll(gen_a)
    result_b = enrollment_engine.enroll(gen_b)
    assert (result_a.reference_response == result_b.reference_response).all()
    assert (result_a.reliability_mask == result_b.reliability_mask).all()


def test_enroll_from_boots_requires_two_images(enrollment_engine):
    with pytest.raises(ValueError):
        enrollment_engine.enroll_from_boots(np.zeros((1, 8), dtype=np.uint8), memory_size_bytes=1, seed=0)


def test_enroll_from_images_rejects_mixed_memory_sizes(generator, enrollment_engine):
    images = generator.generate_boots(3)
    images[0].memory_size_bytes = 999_999  # corrupt for the test
    with pytest.raises(ValueError):
        enrollment_engine.enroll_from_images(images)


def test_enrollment_npz_roundtrip(enrollment_result, tmp_path):
    path = export_npz(enrollment_result, tmp_path / "enrollment.npz")
    reloaded = load_npz(path)
    assert (reloaded.reference_response == enrollment_result.reference_response).all()
    assert (reloaded.reliability_mask == enrollment_result.reliability_mask).all()
    assert reloaded.metadata.device_id == enrollment_result.metadata.device_id
    assert reloaded.metadata.reliable_bit_count == enrollment_result.metadata.reliable_bit_count
