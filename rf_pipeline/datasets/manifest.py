"""Dataset metadata tracking / versioning (Phase F11)."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from rf_pipeline.io.base import IQRecording


@dataclass(slots=True)
class DatasetManifest:
    """Everything needed to reproduce or audit a generated/ingested dataset."""

    dataset_name: str
    dataset_version: str
    seed: int
    labels: list[str]
    split_sizes: dict[str, int]
    num_recordings: int
    sample_rate_hz: float
    created_at: str = field(default_factory=lambda: datetime.now(UTC).isoformat())

    def to_dict(self) -> dict[str, object]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, object]) -> DatasetManifest:
        return cls(**data)  # type: ignore[arg-type]

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(self.to_dict(), indent=2), encoding="utf-8")

    @classmethod
    def load(cls, path: Path) -> DatasetManifest:
        return cls.from_dict(json.loads(path.read_text(encoding="utf-8")))


def build_manifest(
    dataset_name: str,
    dataset_version: str,
    seed: int,
    splits: dict[str, list[IQRecording]],
) -> DatasetManifest:
    all_recordings = [r for group in splits.values() for r in group]
    labels = sorted({r.label for r in all_recordings if r.label is not None})
    sample_rate_hz = all_recordings[0].sample_rate_hz if all_recordings else 0.0
    return DatasetManifest(
        dataset_name=dataset_name,
        dataset_version=dataset_version,
        seed=seed,
        labels=labels,
        split_sizes={name: len(group) for name, group in splits.items()},
        num_recordings=len(all_recordings),
        sample_rate_hz=sample_rate_hz,
    )
