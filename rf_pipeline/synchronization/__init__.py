"""Burst synchronization: energy detection, preamble correlation, cross-correlation alignment, trimming."""

from rf_pipeline.synchronization.alignment import align_to_reference, cross_correlate
from rf_pipeline.synchronization.burst_extraction import extract_bursts
from rf_pipeline.synchronization.energy_detection import detect_energy_regions, sliding_energy
from rf_pipeline.synchronization.pipeline import SynchronizationPipeline
from rf_pipeline.synchronization.preamble import correlate_preamble, find_preamble_start

__all__ = [
    "SynchronizationPipeline",
    "align_to_reference",
    "correlate_preamble",
    "cross_correlate",
    "detect_energy_regions",
    "extract_bursts",
    "find_preamble_start",
    "sliding_energy",
]
