"""Minimal SigMF (https://github.com/sigmf/SigMF) recording reader (Phase F1).

Reads the ``<name>.sigmf-meta`` JSON sidecar for ``core:datatype``,
``core:sample_rate``, and the first capture's ``core:frequency``, then
decodes the paired ``<name>.sigmf-data`` binary accordingly. Only the two
most common baseband datatypes are supported: ``cf32_le`` and ``ci16_le``
(interleaved complex float32 / int16, little-endian) — the ones RTL-SDR
tooling and GNU Radio actually emit.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from rf_pipeline.io.base import IQRecording, IQSource, IQSourceError

_SUPPORTED_DATATYPES = {"cf32_le", "ci16_le"}


def _decode(data_path: Path, datatype: str) -> np.ndarray:
    if datatype == "cf32_le":
        raw = np.fromfile(data_path, dtype="<f4")
        return (raw[0::2] + 1j * raw[1::2]).astype(np.complex64)
    if datatype == "ci16_le":
        raw = np.fromfile(data_path, dtype="<i2").astype(np.float32) / 32768.0
        return (raw[0::2] + 1j * raw[1::2]).astype(np.complex64)
    raise IQSourceError(f"unsupported SigMF core:datatype {datatype!r} (supported: {sorted(_SUPPORTED_DATATYPES)})")


def _meta_and_data_paths(base: Path) -> tuple[Path, Path]:
    if base.suffix == ".sigmf-meta" or base.name.endswith(".sigmf-meta"):
        stem = Path(str(base).removesuffix(".sigmf-meta"))
    elif base.suffix == ".sigmf-data" or base.name.endswith(".sigmf-data"):
        stem = Path(str(base).removesuffix(".sigmf-data"))
    else:
        stem = base
    return Path(f"{stem}.sigmf-meta"), Path(f"{stem}.sigmf-data")


class SigMFIQSource(IQSource):
    """Yields recordings from one SigMF file pair, or every pair under a directory."""

    def __init__(self, path: Path, *, label: str | None = None, infer_label_from_parent: bool = True) -> None:
        super().__init__()
        self.path = Path(path)
        self._explicit_label = label
        self.infer_label_from_parent = infer_label_from_parent
        self._meta_paths: list[Path] = []
        self._cursor = 0

    def connect(self) -> None:
        if self.path.is_dir():
            self._meta_paths = sorted(self.path.rglob("*.sigmf-meta"))
            if not self._meta_paths:
                raise IQSourceError(f"no *.sigmf-meta files under {self.path}")
        else:
            meta_path, data_path = _meta_and_data_paths(self.path)
            if not meta_path.exists() or not data_path.exists():
                raise IQSourceError(f"SigMF pair not found for {self.path} (expected {meta_path} + {data_path})")
            self._meta_paths = [meta_path]
        self._cursor = 0
        self._connected = True

    def disconnect(self) -> None:
        self._connected = False

    def read(self) -> IQRecording | None:
        if not self._connected:
            raise IQSourceError("read() called before connect()")
        if self._cursor >= len(self._meta_paths):
            return None
        meta_path = self._meta_paths[self._cursor]
        self._cursor += 1

        data_path = meta_path.with_suffix("").with_suffix(".sigmf-data")
        if not data_path.exists():
            raise IQSourceError(f"SigMF data file missing for {meta_path}: expected {data_path}")

        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        global_ = meta.get("global", {})
        datatype = global_.get("core:datatype")
        sample_rate_hz = float(global_.get("core:sample_rate", 0.0))
        captures = meta.get("captures", [{}])
        center_freq_hz = float(captures[0].get("core:frequency", 0.0)) if captures else 0.0

        samples = _decode(data_path, datatype)

        label = self._explicit_label
        if label is None and self.infer_label_from_parent:
            label = meta_path.parent.name

        return IQRecording(
            samples=samples,
            sample_rate_hz=sample_rate_hz,
            center_freq_hz=center_freq_hz,
            label=label,
            metadata={"sigmf_meta_path": str(meta_path), "sigmf_global": global_},
        )
