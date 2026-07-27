"""Persist/reload an :class:`EnrollmentResult` (``.npz`` + JSON metadata)."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from puf_simulation.core.models import EnrollmentMetadata, EnrollmentResult


def export_npz(result: EnrollmentResult, path: Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(
        path,
        reference_response=result.reference_response,
        reliability_mask=result.reliability_mask,
        reliability_class=result.reliability_class.astype(str),
        confidence=result.confidence,
        flip_probability=result.flip_probability,
        entropy=result.entropy,
        reliability_score=result.reliability_score,
        ci_low=result.ci_low,
        ci_high=result.ci_high,
        metadata_json=json.dumps(result.metadata.to_dict()),
    )
    return path.with_suffix(".npz") if path.suffix != ".npz" else path


def load_npz(path: Path) -> EnrollmentResult:
    with np.load(path, allow_pickle=False) as data:
        metadata_dict = json.loads(str(data["metadata_json"]))
        return EnrollmentResult(
            reference_response=data["reference_response"],
            reliability_mask=data["reliability_mask"],
            reliability_class=data["reliability_class"].astype(object),
            confidence=data["confidence"],
            flip_probability=data["flip_probability"],
            entropy=data["entropy"],
            reliability_score=data["reliability_score"],
            ci_low=data["ci_low"],
            ci_high=data["ci_high"],
            metadata=EnrollmentMetadata(**metadata_dict),
        )
