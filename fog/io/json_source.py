"""Reads packets from a JSON Lines file (one ``Packet.toJSON()`` object per line)."""

from __future__ import annotations

from pathlib import Path
from typing import TextIO

from fog.io.base import PacketSource, PacketSourceError, RawFrame
from fog.protocol.enums import ParserFormat


class JsonPacketSource(PacketSource):
    def __init__(self, path: Path) -> None:
        super().__init__()
        self._path = Path(path)
        self._fh: TextIO | None = None

    def connect(self) -> None:
        if not self._path.exists():
            raise PacketSourceError(f"JSON file not found: {self._path}")
        self._fh = self._path.open("r", encoding="utf-8")
        self._connected = True

    def disconnect(self) -> None:
        if self._fh is not None:
            self._fh.close()
            self._fh = None
        self._connected = False

    def receive(self, timeout: float | None = None) -> RawFrame | None:
        if self._fh is None:
            raise RuntimeError("JsonPacketSource.receive() called before connect()")
        for line in self._fh:
            stripped = line.strip()
            if stripped:
                return RawFrame(data=stripped, format_hint=ParserFormat.JSON)
        return None  # EOF

    def send(self, data: bytes) -> None:
        return None


def write_json_lines(path: Path, json_lines: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as fh:
        for line in json_lines:
            fh.write(line.rstrip("\n") + "\n")
