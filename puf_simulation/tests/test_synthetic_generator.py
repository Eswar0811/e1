from __future__ import annotations

import numpy as np

from puf_simulation.config.schema import SyntheticConfig
from puf_simulation.synthetic.generator import SRAMGenerator
from puf_simulation.synthetic.noise import NoiseProfile


def test_memory_sizes_produce_correct_bit_counts():
    for size_bytes in (256, 512, 1024, 2048, 4096, 8192):
        gen = SRAMGenerator(SyntheticConfig(memory_size_bytes=size_bytes, seed=1))
        assert gen.num_bits == size_bytes * 8
        assert gen.generate_ideal_image().num_bits == size_bytes * 8


def test_same_seed_same_boot_index_is_reproducible(synthetic_config):
    gen_a = SRAMGenerator(synthetic_config)
    gen_b = SRAMGenerator(synthetic_config)
    assert (gen_a.generate_boot(3).bits == gen_b.generate_boot(3).bits).all()


def test_different_boot_indices_are_independent(generator):
    boot0 = generator.generate_boot(0)
    boot1 = generator.generate_boot(1)
    assert not (boot0.bits == boot1.bits).all()


def test_boot_zero_is_not_correlated_with_fabrication_stream(synthetic_config):
    # Regression test: default_rng((seed, 0)) collapses to default_rng(seed),
    # which is also what cell-profile fabrication uses -- see generator.py's
    # _boot_rng docstring. Boot 0 must not reproduce the fabrication RNG's values.
    fabrication_rng = np.random.default_rng(synthetic_config.seed)
    fabrication_stream = fabrication_rng.random(16)

    gen = SRAMGenerator(synthetic_config)
    boot0_rng = SRAMGenerator._boot_rng(synthetic_config.seed, 0)
    boot0_stream = boot0_rng.random(16)

    assert not np.array_equal(fabrication_stream, boot0_stream)
    assert gen.num_bits > 0  # generator still constructed fine


def test_different_seeds_differ(synthetic_config):
    gen_a = SRAMGenerator(synthetic_config)
    other_config = synthetic_config.model_copy(update={"seed": synthetic_config.seed + 1})
    gen_b = SRAMGenerator(other_config)
    assert not (gen_a.generate_ideal_image().bits == gen_b.generate_ideal_image().bits).all()


def test_generate_boots_returns_requested_count(generator):
    boots = generator.generate_boots(7)
    assert len(boots) == 7
    assert [b.boot_index for b in boots] == list(range(7))


def test_higher_temperature_deviation_increases_flip_rate(generator):
    baseline = generator.generate_boot(0, temperature_c=25.0)
    hot = generator.generate_boot(0, temperature_c=85.0)
    ideal = generator.generate_ideal_image()
    baseline_flips = int((baseline.bits != ideal.bits).sum())
    hot_flips = int((hot.bits != ideal.bits).sum())
    assert hot_flips > baseline_flips


def test_aging_increases_stability(generator):
    fresh = generator.generate_boot(0, aging_cycles=0)
    aged = generator.generate_boot(0, aging_cycles=50_000)
    ideal = generator.generate_ideal_image()
    fresh_flips = int((fresh.bits != ideal.bits).sum())
    aged_flips = int((aged.bits != ideal.bits).sum())
    assert aged_flips <= fresh_flips


def test_noise_profile_random_flip_increases_error_count(generator):
    clean = generator.generate_boot(0)
    noisy = generator.generate_boot(0, noise=NoiseProfile(random_flip_prob=0.3))
    assert int((noisy.bits != clean.bits).sum()) > 0


def test_noise_profile_burst_error_is_contiguous():
    gen = SRAMGenerator(SyntheticConfig(memory_size_bytes=256, seed=5))
    clean = gen.generate_boot(0)
    noise = NoiseProfile(burst_error_prob=1.0, burst_length_range=(8, 8), burst_count_range=(1, 1))
    noisy = gen.generate_boot(0, noise=noise)
    diff_positions = np.flatnonzero(clean.bits != noisy.bits)
    if diff_positions.size:  # a burst may land entirely on already-matching bits by chance
        assert diff_positions.max() - diff_positions.min() < 8
