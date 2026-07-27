from __future__ import annotations

from pathlib import Path

import pytest
import torch

from rf_pipeline.config.schema import ExportFormat
from rf_pipeline.inference.confidence import softmax_probabilities, top_k
from rf_pipeline.inference.engine import InferenceEngine
from rf_pipeline.models.factory import create_model


def test_softmax_probabilities_sums_to_one():
    logits = torch.tensor([[1.0, 2.0, 3.0]])
    probs = softmax_probabilities(logits)
    assert probs.shape == (1, 3)
    assert probs.sum() == pytest.approx(1.0, abs=1e-5)


def test_softmax_temperature_flattens_distribution():
    logits = torch.tensor([[1.0, 5.0]])
    sharp = softmax_probabilities(logits, temperature=1.0)
    flat = softmax_probabilities(logits, temperature=100.0)
    assert flat[0, 0] > sharp[0, 0]  # higher temperature -> closer to uniform


def test_top_k_sorts_descending():
    result = top_k({"a": 0.1, "b": 0.7, "c": 0.2}, k=2)
    assert result == [("b", 0.7), ("c", 0.2)]


def test_inference_engine_predict_and_predict_batch(model_config, feature_config, transform_config, recordings):
    from rf_pipeline.features.factory import create_feature_extractor

    extractor = create_feature_extractor(feature_config, transform_config)
    model = create_model(model_config.model_copy(update={"input_channels": extractor.output_shape[0]}))
    index_to_label = {0: "device_000", 1: "device_001", 2: "device_002"}
    engine = InferenceEngine(model, extractor, index_to_label)

    single = engine.predict(recordings[0])
    assert single.predicted_label in index_to_label.values()
    assert 0.0 <= single.confidence <= 1.0
    assert single.latency_ms >= 0.0
    assert single.true_label == recordings[0].label

    batch = engine.predict_batch(recordings)
    assert len(batch) == len(recordings)
    assert all(0.0 <= r.confidence <= 1.0 for r in batch)


def test_predict_batch_empty_returns_empty(model_config, feature_config, transform_config):
    from rf_pipeline.features.factory import create_feature_extractor

    extractor = create_feature_extractor(feature_config, transform_config)
    model = create_model(model_config.model_copy(update={"input_channels": extractor.output_shape[0]}))
    engine = InferenceEngine(model, extractor, {0: "a", 1: "b", 2: "c"})
    assert engine.predict_batch([]) == []


def test_export_results_csv_and_json(model_config, feature_config, transform_config, recordings, tmp_path: Path):
    from rf_pipeline.features.factory import create_feature_extractor

    extractor = create_feature_extractor(feature_config, transform_config)
    model = create_model(model_config.model_copy(update={"input_channels": extractor.output_shape[0]}))
    engine = InferenceEngine(model, extractor, {0: "device_000", 1: "device_001", 2: "device_002"})
    results = engine.predict_batch(recordings[:3])

    csv_path = tmp_path / "out.csv"
    json_path = tmp_path / "out.json"
    engine.export_results(results, csv_path, ExportFormat.CSV)
    engine.export_results(results, json_path, ExportFormat.JSON)
    assert csv_path.exists() and csv_path.stat().st_size > 0
    assert json_path.exists() and json_path.stat().st_size > 0


def test_export_results_unsupported_format_raises(
    model_config, feature_config, transform_config, recordings, tmp_path: Path
):
    from rf_pipeline.features.factory import create_feature_extractor

    extractor = create_feature_extractor(feature_config, transform_config)
    model = create_model(model_config.model_copy(update={"input_channels": extractor.output_shape[0]}))
    engine = InferenceEngine(model, extractor, {0: "device_000", 1: "device_001", 2: "device_002"})
    results = engine.predict_batch(recordings[:1])
    with pytest.raises(ValueError):
        engine.export_results(results, tmp_path / "out.sqlite", ExportFormat.SQLITE)
