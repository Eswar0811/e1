"""A single-file :class:`~rf_pipeline.io.base.IQSource` (Phase F1)."""

from __future__ import annotations

from pathlib import Path

from rf_pipeline.config.schema import IQEncoding
from rf_pipeline.io import formats
from rf_pipeline.io.base import IQRecording, IQSource, IQSourceError

_READERS = {
    IQEncoding.CF32: formats.read_cf32,
    IQEncoding.CS16: formats.read_cs16,
    IQEncoding.NUMPY: formats.read_numpy,
}


class FileIQSource(IQSource):
    """Reads exactly one IQ recording from a single file, then exhausts."""

    def __init__(
        self,
        path: Path,
        sample_rate_hz: float,
        *,
        encoding: IQEncoding = IQEncoding.CF32,
        center_freq_hz: float = 0.0,
        label: str | None = None,
        hdf5_dataset_key: str = "iq",
    ) -> None:
        super().__init__()
        self.path = Path(path)
        self.sample_rate_hz = sample_rate_hz
        self.encoding = encoding
        self.center_freq_hz = center_freq_hz
        self.label = label
        self.hdf5_dataset_key = hdf5_dataset_key
        self._exhausted = False

    def connect(self) -> None:
        if not self.path.exists():
            raise IQSourceError(f"IQ file not found: {self.path}")
        self._connected = True
        self._exhausted = False

    def disconnect(self) -> None:
        self._connected = False

    def read(self) -> IQRecording | None:
        if not self._connected:
            raise IQSourceError("read() called before connect()")
        if self._exhausted:
            return None
        self._exhausted = True

        metadata: dict[str, object] = {"path": str(self.path)}
        if self.encoding == IQEncoding.HDF5:
            samples, attrs = formats.read_hdf5(self.path, self.hdf5_dataset_key)
            metadata.update(attrs)
        else:
            reader = _READERS[self.encoding]
            samples = reader(self.path)

        return IQRecording(
            samples=samples,
            sample_rate_hz=self.sample_rate_hz,
            center_freq_hz=self.center_freq_hz,
            label=self.label,
            metadata=metadata,
        )
