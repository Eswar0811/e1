"""Replays a previously captured session (see :meth:`RawFrame.to_capture_line`),
honoring the original inter-arrival timing, scaled by ``speed_factor``.

Distinct from :class:`~fog.io.binary_file_source.BinaryFilePacketSource`: this
source reproduces *when* frames arrived, not just *what* they contained —
useful for deterministically re-running a past (possibly attack-laden)
session through the pipeline, e.g. after a bug fix, to confirm behavior.
"""

from __future__ import annotations

import time
from pathlib import Path
from typing import TextIO

from fog.io.base import PacketSource, PacketSourceError, RawFrame


class ReplayPacketSource(PacketSource):
    def __init__(self, path: Path, speed_factor: float = 1.0, loop: bool = False) -> None:
        super().__init__()
        self._path = Path(path)
        self._speed_factor = speed_factor
        self._loop = loop
        self._fh: TextIO | None = None
        self._playback_start: float | None = None

    def connect(self) -> None:
        if not self._path.exists():
            raise PacketSourceError(f"capture file not found: {self._path}")
        self._fh = self._path.open("r", encoding="utf-8")
        self._playback_start = time.time()
        self._connected = True

    def disconnect(self) -> None:
        if self._fh is not None:
            self._fh.close()
            self._fh = None
        self._connected = False

    def _next_line(self) -> str | None:
        assert self._fh is not None
        line = self._fh.readline()
        if line:
            return line
        if self._loop:
            self._fh.seek(0)
            self._playback_start = time.time()
            return self._fh.readline() or None
        return None

    def receive(self, timeout: float | None = None) -> RawFrame | None:
        if self._fh is None:
            raise RuntimeError("ReplayPacketSource.receive() called before connect()")
        line = self._next_line()
        if not line or not line.strip():
            return None

        relative_t, frame = RawFrame.from_capture_line(line.strip())
        target = (self._playback_start or time.time()) + (
            relative_t / self._speed_factor if self._speed_factor > 0 else 0.0
        )
        delay = target - time.time()
        if delay > 0:
            time.sleep(delay)
        return frame

    def send(self, data: bytes) -> None:
        return None
