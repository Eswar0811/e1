"""Adapts :class:`~rf_pipeline.datasets.synthetic.SyntheticDeviceGenerator` to :class:`IQSource` (Phase F1)."""

from __future__ import annotations

from rf_pipeline.config.schema import SyntheticDatasetConfig
from rf_pipeline.datasets.synthetic import SyntheticDeviceGenerator
from rf_pipeline.io.base import IQRecording, IQSource, IQSourceError


class SyntheticIQSource(IQSource):
    """Yields every ``(device, burst)`` recording from a :class:`SyntheticDeviceGenerator`, in order."""

    def __init__(self, config: SyntheticDatasetConfig, seed: int) -> None:
        super().__init__()
        self.generator = SyntheticDeviceGenerator(config, seed)
        self._recordings: list[IQRecording] = []
        self._cursor = 0

    def connect(self) -> None:
        self._recordings = self.generator.iter_dataset()
        self._cursor = 0
        self._connected = True

    def disconnect(self) -> None:
        self._connected = False

    def read(self) -> IQRecording | None:
        if not self._connected:
            raise IQSourceError("read() called before connect()")
        if self._cursor >= len(self._recordings):
            return None
        recording = self._recordings[self._cursor]
        self._cursor += 1
        return recording
