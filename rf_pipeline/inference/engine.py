"""Inference engine (Phase F7): predict / predict_batch / confidence / top_k / export_results.

This is what ``fog``'s authentication pipeline will eventually call to turn
one captured burst into a device prediction + confidence score (future
phase — see the project README's Phase F objective). Nothing here depends
on where the ``IQRecording`` came from.
"""

from __future__ import annotations

import csv
import json
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path

import numpy as np
import torch
from torch import nn

from rf_pipeline.config.schema import ExportFormat
from rf_pipeline.features.base import FeatureExtractor
from rf_pipeline.inference.confidence import softmax_probabilities
from rf_pipeline.inference.confidence import top_k as top_k_probabilities
from rf_pipeline.io.base import IQRecording


@dataclass(slots=True)
class PredictionResult:
    predicted_label: str
    confidence: float
    probabilities: dict[str, float] = field(default_factory=dict)
    latency_ms: float = 0.0
    true_label: str | None = None

    @property
    def correct(self) -> bool | None:
        return None if self.true_label is None else self.predicted_label == self.true_label


class InferenceEngine:
    """Wraps a trained model + feature extractor + label index for single/batch prediction."""

    def __init__(
        self,
        model: nn.Module,
        feature_extractor: FeatureExtractor,
        index_to_label: dict[int, str],
        device: torch.device | None = None,
    ) -> None:
        self.device = device or next(model.parameters()).device
        self.model = model.to(self.device).eval()
        self.feature_extractor = feature_extractor
        self.index_to_label = index_to_label

    def _to_result(self, probabilities: torch.Tensor, latency_ms: float, true_label: str | None) -> PredictionResult:
        probs_np = softmax_probabilities(probabilities.unsqueeze(0))[0]
        pred_index = int(probs_np.argmax())
        prob_dict = {self.index_to_label[i]: float(p) for i, p in enumerate(probs_np)}
        return PredictionResult(
            predicted_label=self.index_to_label[pred_index],
            confidence=float(probs_np[pred_index]),
            probabilities=prob_dict,
            latency_ms=latency_ms,
            true_label=true_label,
        )

    def predict(self, recording: IQRecording) -> PredictionResult:
        """Single-recording prediction; ``latency_ms`` is this call's true end-to-end wall time."""
        start = time.perf_counter()
        features = self.feature_extractor.extract(recording)
        x = torch.from_numpy(features).unsqueeze(0).to(self.device).float()
        with torch.no_grad():
            logits = self.model(x)[0]
        latency_ms = (time.perf_counter() - start) * 1000.0
        return self._to_result(logits, latency_ms, recording.label)

    def predict_batch(self, recordings: list[IQRecording]) -> list[PredictionResult]:
        """Batched forward pass for throughput; ``latency_ms`` is each item's share of the batch time."""
        if not recordings:
            return []

        start = time.perf_counter()
        features = [self.feature_extractor.extract(r) for r in recordings]
        x = torch.from_numpy(np.stack(features)).to(self.device).float()
        with torch.no_grad():
            logits = self.model(x)
        elapsed_ms = (time.perf_counter() - start) * 1000.0
        per_item_ms = elapsed_ms / len(recordings)

        return [self._to_result(logits[i], per_item_ms, recordings[i].label) for i in range(len(recordings))]

    def top_k(self, result: PredictionResult, k: int) -> list[tuple[str, float]]:
        return top_k_probabilities(result.probabilities, k)

    def export_results(self, results: list[PredictionResult], path: Path, fmt: ExportFormat) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)

        if fmt == ExportFormat.JSON:
            path.write_text(json.dumps([asdict(r) for r in results], indent=2), encoding="utf-8")
            return

        if fmt == ExportFormat.CSV:
            fieldnames = ["predicted_label", "true_label", "confidence", "latency_ms", "correct"]
            with path.open("w", newline="", encoding="utf-8") as fh:
                writer = csv.DictWriter(fh, fieldnames=fieldnames)
                writer.writeheader()
                for r in results:
                    writer.writerow(
                        {
                            "predicted_label": r.predicted_label,
                            "true_label": r.true_label,
                            "confidence": r.confidence,
                            "latency_ms": r.latency_ms,
                            "correct": r.correct,
                        }
                    )
            return

        raise ValueError(
            f"InferenceEngine.export_results does not support {fmt!r} (use evaluation.exporters for sqlite)"
        )
