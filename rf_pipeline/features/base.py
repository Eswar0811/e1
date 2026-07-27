"""Interchangeable feature extractors (Phase F5).

Every extractor turns one :class:`~rf_pipeline.io.base.IQRecording` into a
fixed-shape ``numpy`` array (``output_shape``), so :mod:`rf_pipeline.models`
and :mod:`rf_pipeline.datasets` don't need to know which representation is
active — only ``features.yaml``'s ``kind`` decides that
(:func:`rf_pipeline.features.factory.create_feature_extractor`).
"""

from __future__ import annotations

from abc import ABC, abstractmethod

import numpy as np

from rf_pipeline.config.schema import FeatureConfig
from rf_pipeline.io.base import IQRecording


def pad_or_truncate(samples: np.ndarray, length: int) -> np.ndarray:
    """Zero-pad (trailing) or center-crop a 1-D array to exactly ``length`` samples."""
    n = samples.shape[0]
    if n == length:
        return samples
    if n < length:
        return np.concatenate([samples, np.zeros(length - n, dtype=samples.dtype)])
    start = (n - length) // 2
    return samples[start : start + length]


def pad_or_truncate_time_axis(spectrogram: np.ndarray, num_frames: int) -> np.ndarray:
    """Zero-pad (trailing) or truncate a ``(freq, time)`` array along the time axis."""
    n = spectrogram.shape[1]
    if n == num_frames:
        return spectrogram
    if n < num_frames:
        pad = np.zeros((spectrogram.shape[0], num_frames - n), dtype=spectrogram.dtype)
        return np.concatenate([spectrogram, pad], axis=1)
    return spectrogram[:, :num_frames]


class FeatureExtractor(ABC):
    """Base class every feature representation implements."""

    def __init__(self, config: FeatureConfig) -> None:
        self.config = config

    @property
    @abstractmethod
    def output_shape(self) -> tuple[int, ...]:
        """Fixed shape returned by :meth:`extract`, independent of input recording length."""

    @abstractmethod
    def extract(self, recording: IQRecording) -> np.ndarray:
        """Turn one recording into a fixed-shape ``float32`` array matching :attr:`output_shape`."""
