"""Config-driven preprocessing chain (Phase F2).

Each stage is independently toggleable via its own ``enabled`` flag; the
``chain`` field in ``preprocessing.yaml`` controls both which stages run and
in what order, without needing code changes to add/remove/reorder stages.
"""

from __future__ import annotations

from dataclasses import replace

from rf_pipeline.config.schema import PreprocessingConfig
from rf_pipeline.io.base import IQRecording
from rf_pipeline.preprocessing.agc import apply_agc
from rf_pipeline.preprocessing.dc_offset import remove_dc_offset
from rf_pipeline.preprocessing.filtering import bandpass_filter
from rf_pipeline.preprocessing.frequency_correction import correct_frequency_offset, estimate_cfo_hz
from rf_pipeline.preprocessing.iq_imbalance import correct_iq_imbalance
from rf_pipeline.preprocessing.noise_estimation import estimate_noise_floor
from rf_pipeline.preprocessing.normalization import normalize
from rf_pipeline.preprocessing.windowing import apply_window

_KNOWN_STAGES = frozenset(
    {"dc_offset", "iq_imbalance", "frequency_correction", "windowing", "bandpass_filter", "normalization", "agc"}
)


class PreprocessingPipeline:
    """Runs ``config.chain`` in order against one :class:`IQRecording`."""

    def __init__(self, config: PreprocessingConfig) -> None:
        self.config = config
        unknown = set(config.chain) - _KNOWN_STAGES
        if unknown:
            raise ValueError(f"preprocessing.yaml chain has unknown stage(s): {sorted(unknown)}")

    def run(self, recording: IQRecording) -> IQRecording:
        samples = recording.samples
        metadata = dict(recording.metadata)

        for stage in self.config.chain:
            if stage == "dc_offset" and self.config.dc_offset.enabled:
                samples = remove_dc_offset(samples)

            elif stage == "iq_imbalance" and self.config.iq_imbalance.enabled:
                samples = correct_iq_imbalance(samples)

            elif stage == "frequency_correction" and self.config.frequency_correction.enabled:
                freq_cfg = self.config.frequency_correction
                cfo_hz = estimate_cfo_hz(
                    samples,
                    recording.sample_rate_hz,
                    recording.center_freq_hz,
                    freq_cfg.max_search_ppm,
                    freq_cfg.fft_size,
                )
                samples = correct_frequency_offset(samples, recording.sample_rate_hz, cfo_hz)
                metadata["estimated_cfo_hz"] = cfo_hz

            elif stage == "windowing" and self.config.windowing.enabled:
                samples = apply_window(samples, self.config.windowing.window)

            elif stage == "bandpass_filter" and self.config.bandpass_filter.enabled:
                filter_cfg = self.config.bandpass_filter
                samples = bandpass_filter(
                    samples, recording.sample_rate_hz, filter_cfg.low_hz, filter_cfg.high_hz, filter_cfg.order
                )

            elif stage == "normalization" and self.config.normalization.enabled:
                samples = normalize(samples, self.config.normalization.method)

            elif stage == "agc" and self.config.agc.enabled:
                agc_cfg = self.config.agc
                samples = apply_agc(samples, agc_cfg.target_rms, agc_cfg.attack, agc_cfg.release)

        if self.config.noise_estimation.enabled:
            metadata["estimated_noise_floor"] = estimate_noise_floor(samples, recording.sample_rate_hz)

        return replace(recording, samples=samples, metadata=metadata)
