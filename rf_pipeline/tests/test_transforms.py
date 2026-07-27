from __future__ import annotations

import numpy as np
import pytest

from rf_pipeline.config.schema import SpectrogramMode, STFTConfig, TransformConfig
from rf_pipeline.transforms.mel import apply_mel_filterbank, hz_to_mel, mel_filterbank, mel_to_hz
from rf_pipeline.transforms.spectrogram import compute_spectrogram, spectrogram_from_stft
from rf_pipeline.transforms.stft import compute_stft


def test_stft_shape_matches_config():
    cfg = STFTConfig(n_fft=64, hop_length=16, win_length=64)
    samples = (
        np.random.default_rng(0).standard_normal(1024) + 1j * np.random.default_rng(1).standard_normal(1024)
    ).astype(np.complex64)
    freqs, times, zxx = compute_stft(samples, cfg)
    assert freqs.shape == (64,)
    assert zxx.shape[0] == 64
    assert times.shape[0] == zxx.shape[1]


def test_stft_of_pure_tone_peaks_at_correct_bin():
    n_fft = 256
    cfg = STFTConfig(n_fft=n_fft, hop_length=64, win_length=n_fft)
    sample_rate_hz = 1.0
    freq = 0.1  # cycles/sample
    t = np.arange(2048)
    tone = np.exp(1j * 2 * np.pi * freq * t).astype(np.complex64)
    freqs, _times, zxx = compute_stft(tone, cfg)
    magnitude = np.abs(zxx[:, zxx.shape[1] // 2])
    peak_freq = freqs[np.argmax(magnitude)]
    assert abs(peak_freq - freq) < (sample_rate_hz / n_fft) * 2


@pytest.mark.parametrize("mode", list(SpectrogramMode))
def test_spectrogram_modes_produce_real_valued_output(mode):
    cfg = TransformConfig(spectrogram_mode=mode)
    samples = (
        np.random.default_rng(2).standard_normal(1024) + 1j * np.random.default_rng(3).standard_normal(1024)
    ).astype(np.complex64)
    spec = compute_spectrogram(samples, cfg)
    assert spec.dtype == np.float32
    assert np.isfinite(spec).all()


def test_log_spectrogram_le_20log10_of_magnitude_plus_eps():
    cfg = TransformConfig()
    samples = np.ones(512, dtype=np.complex64)
    _f, _t, zxx = compute_stft(samples, cfg.stft)
    log_spec = spectrogram_from_stft(zxx, SpectrogramMode.LOG)
    mag_spec = spectrogram_from_stft(zxx, SpectrogramMode.MAGNITUDE)
    assert np.allclose(log_spec, 20 * np.log10(mag_spec + 1e-12), atol=1e-3)


def test_mel_hz_roundtrip():
    hz = np.array([0.0, 100.0, 1000.0, 8000.0])
    assert np.allclose(mel_to_hz(hz_to_mel(hz)), hz, atol=1e-6)


def test_mel_filterbank_shape_and_nonnegative():
    freqs = np.linspace(-1_000_000, 1_000_000, 256)
    fb = mel_filterbank(freqs, n_mels=20, fmin_hz=0.0, fmax_hz=1_000_000.0)
    assert fb.shape == (20, 256)
    assert (fb >= 0).all()


def test_apply_mel_filterbank_reduces_frequency_axis():
    freqs = np.linspace(-1_000_000, 1_000_000, 256)
    power = np.random.default_rng(5).random((256, 10)).astype(np.float32)
    mel_spec = apply_mel_filterbank(power, freqs, n_mels=32, fmin_hz=0.0, fmax_hz=1_000_000.0)
    assert mel_spec.shape == (32, 10)
