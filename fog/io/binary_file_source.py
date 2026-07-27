"""Reads/writes length-prefixed binary packet frames from/to a flat file.

Frame format on disk: ``<uint16 big-endian length><that many bytes>`` repeated.
"""

from __future__ import annotations

import struct
from pathlib import Path
from typing import BinaryIO

from fog.io.base import PacketSource, PacketSourceError, RawFrame
from fog.protocol.enums import ParserFormat

_LEN_STRUCT = struct.Struct(">H")


class BinaryFilePacketSource(PacketSource):
    """Streams recorded binary frames from a file, as fast as they're read."""

    def __init__(self, path: Path, ack_path: Path | None = None) -> None:
        super().__init__()
        self._path = Path(path)
        self._ack_path = Path(ack_path) if ack_path else None
        self._fh: BinaryIO | None = None
        self._ack_fh: BinaryIO | None = None

    def connect(self) -> None:
        if not self._path.exists():
            raise PacketSourceError(f"binary file not found: {self._path}")
        self._fh = self._path.open("rb")
        if self._ack_path is not None:
            self._ack_path.parent.mkdir(parents=True, exist_ok=True)
            self._ack_fh = self._ack_path.open("ab")
        self._connected = True

    def disconnect(self) -> None:
        if self._fh is not None:
            self._fh.close()
            self._fh = None
        if self._ack_fh is not None:
            self._ack_fh.close()
            self._ack_fh = None
        self._connected = False

    def receive(self, timeout: float | None = None) -> RawFrame | None:
        if self._fh is None:
            raise RuntimeError("BinaryFilePacketSource.receive() called before connect()")
        len_bytes = self._fh.read(_LEN_STRUCT.size)
        if len(len_bytes) < _LEN_STRUCT.size:
            return None  # EOF
        (length,) = _LEN_STRUCT.unpack(len_bytes)
        payload = self._fh.read(length)
        if len(payload) < length:
            return None  # truncated trailing frame
        return RawFrame(data=payload, format_hint=ParserFormat.BINARY)

    def send(self, data: bytes) -> None:
        if self._ack_fh is None:
            return
        self._ack_fh.write(_LEN_STRUCT.pack(len(data)) + data)
        self._ack_fh.flush()


def write_binary_frames(path: Path, frames: list[bytes]) -> None:
    """Utility for writing a file this source can read (used by tests/scripts)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as fh:
        for frame in frames:
            fh.write(_LEN_STRUCT.pack(len(frame)) + frame)
