"""Iterates every IQ file under a directory tree as one :class:`IQSource` (Phase F1).

Convention (matching most public RF fingerprinting datasets): files are laid
out as ``root/<device_label>/*.<ext>``, so the immediate parent directory
name becomes each recording's label. Pass ``infer_label_from_parent=False``
to leave labels unset.
"""

from __future__ import annotations

from pathlib import Path

from rf_pipeline.config.schema import IQEncoding
from rf_pipeline.io.base import IQRecording, IQSource, IQSourceError
from rf_pipeline.io.file_source import FileIQSource

_DEFAULT_GLOBS = {
    IQEncoding.CF32: "*.cf32",
    IQEncoding.CS16: "*.cs16",
    IQEncoding.NUMPY: "*.npy",
    IQEncoding.HDF5: "*.h5",
}


class DirectoryIQSource(IQSource):
    """Yields one :class:`IQRecording` per matching file under ``root``, in sorted order."""

    def __init__(
        self,
        root: Path,
        sample_rate_hz: float,
        *,
        encoding: IQEncoding = IQEncoding.CF32,
        glob_pattern: str | None = None,
        center_freq_hz: float = 0.0,
        infer_label_from_parent: bool = True,
    ) -> None:
        super().__init__()
        self.root = Path(root)
        self.sample_rate_hz = sample_rate_hz
        self.encoding = encoding
        self.glob_pattern = glob_pattern or _DEFAULT_GLOBS[encoding]
        self.center_freq_hz = center_freq_hz
        self.infer_label_from_parent = infer_label_from_parent
        self._paths: list[Path] = []
        self._cursor = 0

    def connect(self) -> None:
        if not self.root.is_dir():
            raise IQSourceError(f"IQ directory not found: {self.root}")
        self._paths = sorted(self.root.rglob(self.glob_pattern))
        if not self._paths:
            raise IQSourceError(f"no files matching {self.glob_pattern!r} under {self.root}")
        self._cursor = 0
        self._connected = True

    def disconnect(self) -> None:
        self._connected = False

    def read(self) -> IQRecording | None:
        if not self._connected:
            raise IQSourceError("read() called before connect()")
        if self._cursor >= len(self._paths):
            return None
        path = self._paths[self._cursor]
        self._cursor += 1

        label = path.parent.name if self.infer_label_from_parent else None
        with FileIQSource(
            path,
            self.sample_rate_hz,
            encoding=self.encoding,
            center_freq_hz=self.center_freq_hz,
            label=label,
        ) as source:
            recording = source.read()
        assert recording is not None
        return recording

    @property
    def num_files(self) -> int:
        return len(self._paths)
