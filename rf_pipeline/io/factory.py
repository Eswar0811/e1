"""Builds the active :class:`IQSource` from configuration alone.

This is the single choke point through which the "synthetic vs. real
hardware" decision flows. Nothing else in the codebase branches on
``IQSourceType`` — see the module docstring of :mod:`rf_pipeline.io.base`.
Moving from simulation to a real RTL-SDR capture requires changing only
``config/config.yaml``'s ``source`` block.
"""

from __future__ import annotations

from pathlib import Path

from rf_pipeline.config.loader import resolve_path
from rf_pipeline.config.schema import DatasetConfig, IQEncoding, IQSourceType, SourceConfig
from rf_pipeline.io.base import IQSource
from rf_pipeline.io.directory_source import DirectoryIQSource
from rf_pipeline.io.file_source import FileIQSource
from rf_pipeline.io.rtlsdr_source import RTLSDRIQSource
from rf_pipeline.io.sigmf_source import SigMFIQSource
from rf_pipeline.io.synthetic_source import SyntheticIQSource


def create_iq_source(
    source_config: SourceConfig,
    *,
    dataset_config: DatasetConfig | None = None,
    seed: int = 42,
) -> IQSource:
    params = source_config.params

    if source_config.type == IQSourceType.SYNTHETIC:
        if dataset_config is None:
            raise ValueError("synthetic source requires dataset_config")
        return SyntheticIQSource(dataset_config.synthetic, seed)

    if source_config.type == IQSourceType.FILE:
        return FileIQSource(
            path=resolve_path(Path(str(params["path"]))),
            sample_rate_hz=float(params["sample_rate_hz"]),
            encoding=IQEncoding(str(params.get("encoding", "cf32"))),
            center_freq_hz=float(params.get("center_freq_hz", 0.0)),
            label=str(params["label"]) if "label" in params else None,
        )

    if source_config.type == IQSourceType.DIRECTORY:
        return DirectoryIQSource(
            root=resolve_path(Path(str(params["root"]))),
            sample_rate_hz=float(params["sample_rate_hz"]),
            encoding=IQEncoding(str(params.get("encoding", "cf32"))),
            center_freq_hz=float(params.get("center_freq_hz", 0.0)),
            infer_label_from_parent=bool(params.get("infer_label_from_parent", True)),
        )

    if source_config.type == IQSourceType.SIGMF:
        return SigMFIQSource(path=resolve_path(Path(str(params["path"]))))

    if source_config.type == IQSourceType.RTLSDR:
        return RTLSDRIQSource(
            device_index=int(params.get("device_index", 0)),
            sample_rate_hz=float(params.get("sample_rate_hz", 2_000_000.0)),
            center_freq_hz=float(params.get("center_freq_hz", 433_000_000.0)),
            gain_db=float(params["gain_db"]) if "gain_db" in params else None,
            num_samples_per_read=int(params.get("num_samples_per_read", 262_144)),
        )

    raise ValueError(f"unknown IQ source type {source_config.type!r}")
