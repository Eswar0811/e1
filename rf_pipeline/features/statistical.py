"""Statistical descriptors / higher-order moments feature (Phase F5).

A 1-D feature vector rather than an image — pairs with classical
scikit-learn classifiers, not the CNN path (``models``/``training``), which
consumes 2-D `spectrogram`/`log_spectrogram` or 2-channel `raw_iq` tensors
instead. Provided as an interchangeable extractor for that use case.
"""

from __future__ import annotations

import numpy as np

from rf_pipeline.features.base import FeatureExtractor, pad_or_truncate
from rf_pipeline.io.base import IQRecording

_COMPONENT_NAMES = ("i", "q", "magnitude", "phase")


def _central_moments(arr: np.ndarray, max_order: int) -> list[float]:
    mean = float(np.mean(arr))
    centered = arr - mean
    moments = [mean, float(np.mean(centered**2))]  # mean, variance
    for order in range(3, max_order + 1):
        moments.append(float(np.mean(centered**order)))
    return moments


class StatisticalFeatureExtractor(FeatureExtractor):
    """Mean/variance/higher-order central moments of I, Q, magnitude, and phase."""

    @property
    def _moments_per_component(self) -> int:
        return self.config.statistical.max_moment_order  # mean, variance, then orders 3..max_moment_order

    @property
    def output_shape(self) -> tuple[int, ...]:
        return (len(_COMPONENT_NAMES) * self._moments_per_component,)

    def extract(self, recording: IQRecording) -> np.ndarray:
        samples = pad_or_truncate(recording.samples, self.config.fixed_length_samples)
        components = {
            "i": samples.real,
            "q": samples.imag,
            "magnitude": np.abs(samples),
            "phase": np.angle(samples),
        }

        features: list[float] = []
        for name in _COMPONENT_NAMES:
            features.extend(_central_moments(components[name], self.config.statistical.max_moment_order))

        vector = np.asarray(features, dtype=np.float32)
        if self.config.normalize:
            std = vector.std()
            vector = (vector - vector.mean()) / std if std > 1e-12 else vector - vector.mean()
        return vector
