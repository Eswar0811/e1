from __future__ import annotations

import numpy as np
import pytest

from rf_pipeline.config.schema import NormalizationMethod, PreprocessingConfig, WindowFunction
from rf_pipeline.io.base import IQRecording
from rf_pipeline.preprocessing.agc import apply_agc
from rf_pipeline.preprocessing.dc_offset import remove_dc_offset
from rf_pipeline.preprocessing.filtering import bandpass_filter
from rf_pipeline.preprocessing.frequency_correction import correct_frequency_offset, estimate_cfo_hz
from rf_pipeline.preprocessing.iq_imbalance import correct_iq_imbalance
from rf_pipeline.preprocessing.noise_estimation import estimate_noise_floor, estimate_snr_db
from rf_pipeline.preprocessing.normalization import normalize
from rf_pipeline.preprocessing.pipeline import PreprocessingPipeline
from rf_pipeline.preprocessing.windowing import apply_window, window_function


def test_remove_dc_offset_zeros_the_mean():
    samples = (np.ones(100) * (2 + 3j) + np.random.default_rng(0).normal(0, 0.01, 100)).astype(np.complex64)
    cleaned = remove_dc_offset(samples)
    assert abs(np.mean(cleaned)) < 1e-3


def test_correct_iq_imbalance_reduces_correlation():
    rng = np.random.default_rng(1)
    i = rng.standard_normal(4096)
    q_true = rng.standard_normal(4096)
    imbalanced = (i + 1j * (0.6 * q_true + 0.4 * i)).astype(np.complex64)  # inject correlation between I and Q
    corrected = correct_iq_imbalance(imbalanced)
    rho_before = abs(np.mean(imbalanced.real * imbalanced.imag))
    rho_after = abs(np.mean(corrected.real * corrected.imag))
    assert rho_after < rho_before


def test_frequency_correction_estimates_known_offset():
    sample_rate_hz = 1_000_000.0
    center_freq_hz = 400_000_000.0
    true_offset_hz = 5_000.0
    n = 4096
    t = np.arange(n) / sample_rate_hz
    tone = np.exp(1j * 2 * np.pi * true_offset_hz * t).astype(np.complex64)

    estimated = estimate_cfo_hz(tone, sample_rate_hz, center_freq_hz, max_search_ppm=50.0, fft_size=n)
    assert abs(estimated - true_offset_hz) < (sample_rate_hz / n) * 2

    corrected = correct_frequency_offset(tone, sample_rate_hz, estimated)
    residual = estimate_cfo_hz(corrected, sample_rate_hz, center_freq_hz, max_search_ppm=50.0, fft_size=n)
    assert abs(residual) < abs(true_offset_hz)


@pytest.mark.parametrize("method", list(NormalizationMethod))
def test_normalize_methods_run_and_preserve_length(method):
    samples = (
        np.random.default_rng(2).standard_normal(512) + 1j * np.random.default_rng(3).standard_normal(512)
    ).astype(np.complex64)
    out = normalize(samples, method)
    assert out.shape == samples.shape
    assert out.dtype == np.complex64


def test_normalize_unit_energy_gives_unit_rms():
    samples = (np.random.default_rng(4).standard_normal(2048) * 5).astype(np.complex64)
    out = normalize(samples, NormalizationMethod.UNIT_ENERGY)
    assert abs(np.sqrt(np.mean(np.abs(out) ** 2)) - 1.0) < 1e-4


@pytest.mark.parametrize("window", list(WindowFunction))
def test_window_function_shapes(window):
    w = window_function(window, 128)
    assert w.shape == (128,)
    windowed = apply_window(np.ones(128, dtype=np.complex64), window)
    assert np.allclose(windowed.real, w, atol=1e-5)


def test_bandpass_filter_attenuates_out_of_band_tone():
    sample_rate_hz = 1_000_000.0
    n = 4096
    t = np.arange(n) / sample_rate_hz
    out_of_band = np.exp(1j * 2 * np.pi * 450_000 * t).astype(np.complex64)
    filtered = bandpass_filter(out_of_band, sample_rate_hz, low_hz=10_000, high_hz=100_000, order=4)
    assert np.mean(np.abs(filtered) ** 2) < np.mean(np.abs(out_of_band) ** 2) * 0.5


def test_bandpass_filter_rejects_invalid_band():
    with pytest.raises(ValueError):
        bandpass_filter(np.zeros(100, dtype=np.complex64), 1000.0, low_hz=400, high_hz=100)


def test_noise_estimation_recovers_known_noise_power():
    rng = np.random.default_rng(5)
    noise_power = 0.01
    noise = np.sqrt(noise_power / 2) * (rng.standard_normal(8192) + 1j * rng.standard_normal(8192))
    estimated = estimate_noise_floor(noise.astype(np.complex64), sample_rate_hz=2_000_000.0)
    assert estimated == pytest.approx(noise_power, rel=0.5)


def test_estimate_snr_db_higher_for_stronger_signal():
    rng = np.random.default_rng(6)
    n = 8192
    noise = 0.05 * (rng.standard_normal(n) + 1j * rng.standard_normal(n))
    weak = (0.1 * np.ones(n) + noise).astype(np.complex64)
    strong = (2.0 * np.ones(n) + noise).astype(np.complex64)
    assert estimate_snr_db(strong, 2_000_000.0) > estimate_snr_db(weak, 2_000_000.0)


def test_apply_agc_normalizes_amplitude_jump():
    n = 2000
    samples = np.concatenate([np.ones(n // 2), np.ones(n // 2) * 5]).astype(np.complex64)
    out = apply_agc(samples, target_rms=1.0, attack=0.5, release=0.5)
    assert np.abs(out[-1]) == pytest.approx(1.0, rel=0.2)


def test_pipeline_runs_configured_chain(one_recording):
    pipeline = PreprocessingPipeline(PreprocessingConfig())
    out = pipeline.run(one_recording)
    assert out.samples.shape == one_recording.samples.shape
    assert out.label == one_recording.label
    assert "estimated_noise_floor" in out.metadata


def test_pipeline_rejects_unknown_stage():
    with pytest.raises(ValueError):
        PreprocessingPipeline(PreprocessingConfig(chain=["not_a_real_stage"]))


def test_pipeline_preserves_recording_length_and_dtype():
    rec = IQRecording(samples=np.random.default_rng(7).standard_normal(1000).astype(np.complex64), sample_rate_hz=1e6)
    out = PreprocessingPipeline(PreprocessingConfig()).run(rec)
    assert out.samples.dtype == np.complex64
    assert out.num_samples == rec.num_samples
