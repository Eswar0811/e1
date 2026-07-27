"""Raw IQ feature: 2-channel (I, Q) real tensor (Phase F5)."""

from __future__ import annotations

import numpy as np

from rf_pipeline.features.base import FeatureExtractor, pad_or_truncate
from rf_pipeline.io.base import IQRecording


class RawIQFeatureExtractor(FeatureExtractor):
    """``(2, 1, fixed_length_samples)`` — I on channel 0, Q on channel 1.

    The singleton height dimension keeps every feature kind's output a
    uniform ``(channels, H, W)`` tensor, so ``rf_pipeline.models``' Conv2d
    architectures accept any of them interchangeably.
    """

    @property
    def output_shape(self) -> tuple[int, ...]:
        return (2, 1, self.config.fixed_length_samples)

    def extract(self, recording: IQRecording) -> np.ndarray:
        samples = pad_or_truncate(recording.samples, self.config.fixed_length_samples)
        arr = np.stack([samples.real, samples.imag]).astype(np.float32)
        if self.config.normalize:
            peak = np.max(np.abs(arr))
            if peak > 1e-12:
                arr = arr / peak
        return arr[:, np.newaxis, :]
