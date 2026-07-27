"""Configurable signal-preprocessing chain: DC offset, IQ imbalance, CFO, filtering, normalization, AGC."""

from rf_pipeline.preprocessing.agc import apply_agc
from rf_pipeline.preprocessing.dc_offset import remove_dc_offset
from rf_pipeline.preprocessing.filtering import bandpass_filter
from rf_pipeline.preprocessing.frequency_correction import correct_frequency_offset, estimate_cfo_hz
from rf_pipeline.preprocessing.iq_imbalance import correct_iq_imbalance
from rf_pipeline.preprocessing.noise_estimation import estimate_noise_floor, estimate_snr_db
from rf_pipeline.preprocessing.normalization import normalize
from rf_pipeline.preprocessing.pipeline import PreprocessingPipeline
from rf_pipeline.preprocessing.windowing import apply_window, window_function

__all__ = [
    "PreprocessingPipeline",
    "apply_agc",
    "apply_window",
    "bandpass_filter",
    "correct_frequency_offset",
    "correct_iq_imbalance",
    "estimate_cfo_hz",
    "estimate_noise_floor",
    "estimate_snr_db",
    "normalize",
    "remove_dc_offset",
    "window_function",
]
