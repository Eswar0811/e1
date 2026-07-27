"""Config-driven synchronization pipeline (Phase F3).

Energy detection -> (optional preamble refinement) -> burst extraction.
"""

from __future__ import annotations

from dataclasses import replace

import numpy as np

from rf_pipeline.config.schema import SynchronizationConfig
from rf_pipeline.io.base import IQRecording
from rf_pipeline.preprocessing.noise_estimation import estimate_noise_floor
from rf_pipeline.synchronization.burst_extraction import extract_bursts
from rf_pipeline.synchronization.energy_detection import detect_energy_regions
from rf_pipeline.synchronization.preamble import find_preamble_start


class SynchronizationPipeline:
    """Turns one long :class:`IQRecording` into zero or more synchronized burst recordings."""

    def __init__(self, config: SynchronizationConfig) -> None:
        self.config = config

    def extract_bursts(self, recording: IQRecording, preamble_reference: np.ndarray | None = None) -> list[IQRecording]:
        cfg = self.config
        samples = recording.samples
        noise_floor = estimate_noise_floor(samples, recording.sample_rate_hz)

        regions: list[tuple[int, int]] = []
        if cfg.energy_detection.enabled:
            regions = detect_energy_regions(
                samples,
                cfg.energy_detection.window_samples,
                cfg.energy_detection.threshold_db_above_noise,
                noise_floor,
            )

        if cfg.preamble_detection.enabled and preamble_reference is not None:
            refined: list[tuple[int, int]] = []
            for start, end in regions:
                local_start = find_preamble_start(
                    samples[start:end], preamble_reference, cfg.preamble_detection.correlation_threshold
                )
                if local_start is not None:
                    refined.append((start + local_start, end))
                else:
                    refined.append((start, end))
            regions = refined

        bursts = extract_bursts(
            samples,
            regions,
            cfg.burst_extraction.pre_padding_samples,
            cfg.burst_extraction.post_padding_samples,
            cfg.burst_extraction.min_burst_samples,
            cfg.burst_extraction.max_burst_samples,
        )

        results = []
        for index, (start, end, burst_samples) in enumerate(bursts):
            metadata = dict(recording.metadata)
            metadata.update({"sync_burst_index": index, "sync_start_sample": start, "sync_end_sample": end})
            results.append(replace(recording, samples=burst_samples, metadata=metadata))
        return results
