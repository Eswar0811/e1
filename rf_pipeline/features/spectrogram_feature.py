"""Spectrogram / log-spectrogram features: single-channel 2-D image tensor (Phase F5)."""

from __future__ import annotations

import numpy as np

from rf_pipeline.config.schema import FeatureConfig, SpectrogramMode, TransformConfig
from rf_pipeline.features.base import FeatureExtractor, pad_or_truncate, pad_or_truncate_time_axis
from rf_pipeline.io.base import IQRecording
from rf_pipeline.transforms.spectrogram import spectrogram_from_stft
from rf_pipeline.transforms.stft import compute_stft


class SpectrogramFeatureExtractor(FeatureExtractor):
    """``(1, n_fft, num_frames)`` spectrogram image, mode fixed at construction time.

    ``num_frames`` is derived once from ``feature_config.fixed_length_samples``
    and the STFT window/hop so every extraction has an identical shape,
    independent of the recording's actual (pre-padding) length.
    """

    def __init__(
        self, feature_config: FeatureConfig, transform_config: TransformConfig, mode: SpectrogramMode | None = None
    ) -> None:
        super().__init__(feature_config)
        self.transform_config = transform_config
        self.mode = mode or transform_config.spectrogram_mode

    @property
    def num_frames(self) -> int:
        n = self.config.fixed_length_samples
        win = self.transform_config.stft.win_length
        hop = self.transform_config.stft.hop_length
        if n < win:
            return 1
        return (n - win) // hop + 1

    @property
    def output_shape(self) -> tuple[int, ...]:
        return (1, self.transform_config.stft.n_fft, self.num_frames)

    def extract(self, recording: IQRecording) -> np.ndarray:
        samples = pad_or_truncate(recording.samples, self.config.fixed_length_samples)
        _freqs, _times, zxx = compute_stft(samples, self.transform_config.stft)
        spec = spectrogram_from_stft(zxx, self.mode)
        spec = pad_or_truncate_time_axis(spec, self.num_frames)

        if self.config.normalize:
            mean, std = spec.mean(), spec.std()
            spec = (spec - mean) / std if std > 1e-12 else spec - mean

        return spec[np.newaxis, :, :].astype(np.float32)


class LogSpectrogramFeatureExtractor(SpectrogramFeatureExtractor):
    """Same as :class:`SpectrogramFeatureExtractor` with the mode pinned to log-magnitude (dB)."""

    def __init__(self, feature_config: FeatureConfig, transform_config: TransformConfig) -> None:
        super().__init__(feature_config, transform_config, mode=SpectrogramMode.LOG)
