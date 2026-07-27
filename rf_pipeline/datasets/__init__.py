"""Synthetic multi-device generator, splitting, manifest/versioning, and the torch Dataset wrapper."""

from rf_pipeline.datasets.dataset import RFFingerprintDataset, build_label_index
from rf_pipeline.datasets.manifest import DatasetManifest, build_manifest
from rf_pipeline.datasets.splits import stratified_split
from rf_pipeline.datasets.synthetic import DeviceFingerprint, SyntheticDeviceGenerator

__all__ = [
    "DatasetManifest",
    "DeviceFingerprint",
    "RFFingerprintDataset",
    "SyntheticDeviceGenerator",
    "build_label_index",
    "build_manifest",
    "stratified_split",
]
