"""``torch.utils.data.Dataset`` wrapper around a list of :class:`IQRecording` (Phase F6+).

``torch`` is imported lazily so the rest of ``rf_pipeline`` (io,
preprocessing, synchronization, transforms, features, dataset generation)
works without it installed — see ``rf_pipeline/models/README.md`` for the
same convention applied to the CNN modules.
"""

from __future__ import annotations

from typing import Any

from rf_pipeline.features.base import FeatureExtractor
from rf_pipeline.io.base import IQRecording

_IMPORT_HINT = "training/inference requires torch: pip install -e '.[rf]' (or `pip install torch`)"


def build_label_index(recordings: list[IQRecording]) -> dict[str, int]:
    """Deterministic label -> class-index mapping, sorted so it's stable across runs."""
    labels = sorted({r.label for r in recordings if r.label is not None})
    return {label: index for index, label in enumerate(labels)}


class RFFingerprintDataset:
    """Lazily extracts features from each recording; ``__getitem__`` returns ``(tensor, class_index)``."""

    def __init__(
        self,
        recordings: list[IQRecording],
        label_to_index: dict[str, int],
        feature_extractor: FeatureExtractor,
    ) -> None:
        try:
            import torch  # noqa: F401
        except ImportError as exc:
            raise ImportError(_IMPORT_HINT) from exc

        self.recordings = recordings
        self.label_to_index = label_to_index
        self.feature_extractor = feature_extractor

    def __len__(self) -> int:
        return len(self.recordings)

    def __getitem__(self, index: int) -> tuple[Any, int]:
        import torch

        recording = self.recordings[index]
        features = self.feature_extractor.extract(recording)
        if recording.label is None:
            raise ValueError(f"recording at index {index} has no label, cannot map to a class index")
        return torch.from_numpy(features), self.label_to_index[recording.label]
