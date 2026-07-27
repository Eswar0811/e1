from __future__ import annotations

import numpy as np

from rf_pipeline.config.schema import SynchronizationConfig
from rf_pipeline.synchronization.alignment import align_to_reference, cross_correlate
from rf_pipeline.synchronization.burst_extraction import extract_bursts
from rf_pipeline.synchronization.energy_detection import detect_energy_regions, sliding_energy
from rf_pipeline.synchronization.pipeline import SynchronizationPipeline
from rf_pipeline.synchronization.preamble import correlate_preamble, find_preamble_start


def _noise_then_burst_then_noise(rng, noise_len=500, burst_len=300, burst_amp=5.0):
    noise1 = 0.1 * (rng.standard_normal(noise_len) + 1j * rng.standard_normal(noise_len))
    burst = burst_amp * (rng.standard_normal(burst_len) + 1j * rng.standard_normal(burst_len))
    noise2 = 0.1 * (rng.standard_normal(noise_len) + 1j * rng.standard_normal(noise_len))
    return np.concatenate([noise1, burst, noise2]).astype(np.complex64), noise_len, burst_len


def test_energy_detection_finds_the_burst_region():
    rng = np.random.default_rng(0)
    samples, start, length = _noise_then_burst_then_noise(rng)
    noise_floor = 0.01
    regions = detect_energy_regions(samples, window_samples=32, threshold_db_above_noise=6.0, noise_floor=noise_floor)
    assert len(regions) >= 1
    region_start, region_end = max(regions, key=lambda r: r[1] - r[0])
    assert abs(region_start - start) < 100
    assert abs(region_end - (start + length)) < 100


def test_sliding_energy_matches_local_power():
    # Away from the edges, "same"-mode convolution isn't affected by the
    # implicit zero-padding a boxcar kernel sees at the signal boundary.
    samples = np.ones(200, dtype=np.complex64) * 2.0
    energy = sliding_energy(samples, window_samples=10)
    assert np.allclose(energy[20:-20], 4.0, atol=1e-6)


def test_extract_bursts_pads_and_filters_short_regions():
    samples = np.arange(1000).astype(np.complex64)
    bursts = extract_bursts(
        samples,
        [(100, 200), (500, 505)],
        pre_padding_samples=10,
        post_padding_samples=10,
        min_burst_samples=50,
        max_burst_samples=1000,
    )
    assert len(bursts) == 1  # the (500, 505) region is too short even after padding
    start, end, burst = bursts[0]
    assert start == 90 and end == 210
    assert burst.shape[0] == 120


def test_extract_bursts_truncates_from_start_when_too_long():
    samples = np.arange(1000).astype(np.complex64)
    bursts = extract_bursts(
        samples, [(0, 1000)], pre_padding_samples=0, post_padding_samples=0, min_burst_samples=1, max_burst_samples=100
    )
    _start, _end, burst = bursts[0]
    assert burst.shape[0] == 100


def test_correlate_preamble_peaks_at_injected_location():
    rng = np.random.default_rng(1)
    reference = (rng.standard_normal(64) + 1j * rng.standard_normal(64)).astype(np.complex64)
    noise = 0.05 * (rng.standard_normal(500) + 1j * rng.standard_normal(500))
    samples = noise.astype(np.complex64)
    injected_at = 200
    samples[injected_at : injected_at + 64] = reference

    start = find_preamble_start(samples, reference, threshold=0.5)
    assert start == injected_at


def test_correlate_preamble_returns_none_below_threshold():
    rng = np.random.default_rng(2)
    reference = (rng.standard_normal(64) + 1j * rng.standard_normal(64)).astype(np.complex64)
    noise = (rng.standard_normal(500) + 1j * rng.standard_normal(500)).astype(np.complex64)
    assert find_preamble_start(noise, reference, threshold=0.99) is None


def test_correlate_preamble_empty_when_reference_longer_than_signal():
    correlation = correlate_preamble(np.zeros(4, dtype=np.complex64), np.zeros(8, dtype=np.complex64))
    assert correlation.size == 0


def test_align_to_reference_finds_shift():
    rng = np.random.default_rng(3)
    reference = (rng.standard_normal(50) + 1j * rng.standard_normal(50)).astype(np.complex64)
    shift = 20
    samples = np.concatenate([np.zeros(shift, dtype=np.complex64), reference, np.zeros(30, dtype=np.complex64)])
    offset, aligned = align_to_reference(samples, reference)
    assert offset == shift
    assert np.allclose(aligned, reference)


def test_cross_correlate_output_length():
    a = np.ones(10, dtype=np.complex64)
    b = np.ones(5, dtype=np.complex64)
    assert cross_correlate(a, b).shape[0] == 14


def test_synchronization_pipeline_recovers_synthetic_burst(one_recording):
    pipeline = SynchronizationPipeline(SynchronizationConfig())
    bursts = pipeline.extract_bursts(one_recording)
    assert len(bursts) >= 1
    truth_start = one_recording.metadata["burst_start_sample"]
    found_start = bursts[0].metadata["sync_start_sample"]
    assert abs(found_start - truth_start) < 200


def test_synchronization_pipeline_disabled_energy_detection_finds_nothing():
    config = SynchronizationConfig()
    config.energy_detection.enabled = False
    pipeline = SynchronizationPipeline(config)
    from rf_pipeline.io.base import IQRecording

    rec = IQRecording(samples=np.random.default_rng(4).standard_normal(500).astype(np.complex64), sample_rate_hz=1e6)
    assert pipeline.extract_bursts(rec) == []
