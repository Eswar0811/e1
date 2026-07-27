"""Phase H1 -- live RF fingerprint authentication.

Receives raw IQ (from a live/simulated capture or a replayed recording),
generates a spectrogram, runs it through the trained Phase G CNN, and returns
the predicted node, its RF confidence (Cphi), and per-stage latency.

Deliberately reuses two existing, already-tested pipelines end to end rather
than reimplementing either:

* burst detection + spectrogram generation: ``ehclap_rf_original.rf_preprocess``
  -- the *exact* functions that produced the PNGs ``experiment3`` trained on.
  Using ``rf_pipeline``'s own (differently-shaped) spectrogram feature
  extractor here would feed the CNN inputs with different statistics than it
  was trained on.
* checkpoint loading + inference + Cphi: ``experiment3.infer`` /
  ``experiment3.confidence`` -- the Phase G training/evaluation code path.

IQ *capture* itself goes through ``rf_pipeline.io`` (``IQSource`` / the
synthetic/file/directory/RTL-SDR sources), since that abstraction is
transport-agnostic and already supports the "synthetic today, real RTL-SDR
hardware later, zero code change" swap.
"""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import torch

from authentication.config import BurstDetectionConfig, RFCaptureConfig, RFModelConfig, RFSourceType, SpectrogramConfig
from ehclap_rf_original.rf_preprocess import detect_bursts, save_spectrogram_png, stft_image
from experiment3.infer import load_checkpoint, predict
from rf_pipeline.config.schema import DatasetConfig, IQSourceType, SyntheticDatasetConfig
from rf_pipeline.config.schema import SourceConfig as RFPipelineSourceConfig
from rf_pipeline.io.base import IQSource
from rf_pipeline.io.factory import create_iq_source as _rf_pipeline_create_iq_source

_SOURCE_TYPE_MAP = {
    RFSourceType.SYNTHETIC: IQSourceType.SYNTHETIC,
    RFSourceType.FILE: IQSourceType.FILE,
    RFSourceType.DIRECTORY: IQSourceType.DIRECTORY,
    RFSourceType.SIGMF: IQSourceType.SIGMF,
    RFSourceType.RTLSDR: IQSourceType.RTLSDR,
}


def create_iq_source(config: RFCaptureConfig, seed: int = 42) -> IQSource:
    """Build the active :class:`IQSource` from a Phase H10 :class:`RFCaptureConfig`,
    delegating to ``rf_pipeline.io.factory.create_iq_source`` (mirrors that
    module's "synthetic vs. real hardware" single choke point)."""
    rf_pipeline_type = _SOURCE_TYPE_MAP[config.source_type]
    params = dict(config.params)
    params.setdefault("sample_rate_hz", config.rtl_sdr_sample_rate)
    params.setdefault("center_freq_hz", config.center_freq_hz)
    if config.source_type is RFSourceType.RTLSDR:
        params.setdefault("device_index", config.device_index)
        if config.gain is not None:
            params.setdefault("gain_db", config.gain)
        params.setdefault(
            "num_samples_per_read", int(config.rtl_sdr_sample_rate * config.capture_duration)
        )

    source_config = RFPipelineSourceConfig(type=rf_pipeline_type, params=params)
    dataset_config = None
    if config.source_type is RFSourceType.SYNTHETIC:
        synthetic_overrides = {k: v for k, v in config.params.items() if k in SyntheticDatasetConfig.model_fields}
        dataset_config = DatasetConfig(synthetic=SyntheticDatasetConfig(**synthetic_overrides))

    return _rf_pipeline_create_iq_source(source_config, dataset_config=dataset_config, seed=seed)


@dataclass(slots=True)
class RFIdentificationResult:
    """One RF-fingerprint identification, with per-stage latency (Phase H6)."""

    predicted_node: str | None
    confidence: float
    class_probabilities: dict[str, float] = field(default_factory=dict)
    burst_found: bool = False
    error: str | None = None
    capture_latency_ms: float = 0.0
    preprocessing_latency_ms: float = 0.0
    inference_latency_ms: float = 0.0

    @property
    def total_latency_ms(self) -> float:
        return self.capture_latency_ms + self.preprocessing_latency_ms + self.inference_latency_ms

    @property
    def ok(self) -> bool:
        return self.error is None and self.burst_found


def _pick_burst(bursts: list[dict], samples: np.ndarray) -> dict:
    """Pick the burst to identify from when a capture window contains more
    than one candidate: the widest window, i.e. the strongest/most sustained
    transmission (a short capture window sized around one LoRa packet should
    normally contain exactly one)."""
    return max(bursts, key=lambda b: b["end_sample"] - b["start_sample"])


class RFAuthenticator:
    """Loads the trained CNN once; identifies many IQ captures against it."""

    def __init__(
        self,
        model_config: RFModelConfig | None = None,
        burst_detection: BurstDetectionConfig | None = None,
        spectrogram: SpectrogramConfig | None = None,
        *,
        checkpoint_path: str | Path | None = None,
        device: torch.device | None = None,
    ) -> None:
        model_config = model_config or RFModelConfig()
        self.burst_detection = burst_detection or BurstDetectionConfig()
        self.spectrogram = spectrogram or SpectrogramConfig()
        self.keep_spectrograms = model_config.keep_spectrograms
        self.scratch_dir = Path(model_config.scratch_dir)
        self.scratch_dir.mkdir(parents=True, exist_ok=True)

        if device is not None:
            resolved_device = device
        elif model_config.device == "auto":
            resolved_device = None
        else:
            resolved_device = torch.device(model_config.device)
        path = checkpoint_path if checkpoint_path is not None else model_config.model_path
        loaded = load_checkpoint(path, resolved_device)
        self._model, self._idx_to_class, self._model_train_config, self._device = loaded

    def _save_spectrogram(self, img: np.ndarray) -> Path:
        out_path = self.scratch_dir / f"packet_{uuid.uuid4().hex}.png"
        save_spectrogram_png(img, out_path)
        return out_path

    def identify_from_iq(self, samples: np.ndarray, sample_rate_hz: float) -> RFIdentificationResult:
        """Run burst detection -> spectrogram -> CNN inference on raw IQ already in memory."""
        t_pre0 = time.perf_counter()
        bd = self.burst_detection
        try:
            bursts = detect_bursts(
                samples,
                sample_rate=sample_rate_hz,
                block_size=bd.block_size,
                threshold_mad=bd.threshold_mad,
                min_gap_ms=bd.min_gap_ms,
                pad_ms=bd.pad_ms,
                window_ms=bd.window_ms,
            )
        except (RuntimeError, ValueError) as exc:
            return RFIdentificationResult(
                predicted_node=None,
                confidence=0.0,
                burst_found=False,
                error=str(exc),
                preprocessing_latency_ms=(time.perf_counter() - t_pre0) * 1000,
            )

        burst = _pick_burst(bursts, samples)
        segment = samples[burst["start_sample"] : burst["end_sample"]]

        spec = self.spectrogram
        img = stft_image(
            segment,
            sample_rate=sample_rate_hz,
            nperseg=spec.nperseg,
            noverlap=spec.noverlap,
            crop_size=spec.crop_size,
            use_adjacent_ratio=spec.use_adjacent_ratio,
        )
        preprocessing_latency_ms = (time.perf_counter() - t_pre0) * 1000

        t_inf0 = time.perf_counter()
        spec_path = self._save_spectrogram(img)
        try:
            result = predict(
                spec_path,
                model=self._model,
                idx_to_class=self._idx_to_class,
                config=self._model_train_config,
                device=self._device,
            )
        finally:
            if not self.keep_spectrograms:
                spec_path.unlink(missing_ok=True)
        inference_latency_ms = (time.perf_counter() - t_inf0) * 1000

        return RFIdentificationResult(
            predicted_node=result["predicted_node"],
            confidence=result["confidence"],
            class_probabilities=result["class_probabilities"],
            burst_found=True,
            error=None,
            preprocessing_latency_ms=preprocessing_latency_ms,
            inference_latency_ms=inference_latency_ms,
        )

    def identify_from_source(self, iq_source: IQSource) -> RFIdentificationResult:
        """Capture the next recording from ``iq_source`` and identify it, with
        capture latency (Phase H6) measured around the ``read()`` call."""
        t_cap0 = time.perf_counter()
        recording = iq_source.read()
        capture_latency_ms = (time.perf_counter() - t_cap0) * 1000

        if recording is None:
            return RFIdentificationResult(
                predicted_node=None,
                confidence=0.0,
                burst_found=False,
                error="IQ source exhausted: no recording available",
                capture_latency_ms=capture_latency_ms,
            )

        result = self.identify_from_iq(recording.samples, recording.sample_rate_hz)
        result.capture_latency_ms = capture_latency_ms
        return result
