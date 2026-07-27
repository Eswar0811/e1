"""Reads packets from a CSV file whose header matches :data:`fog.protocol.packet.CSV_FIELDS`."""

from __future__ import annotations

import csv
import io
from pathlib import Path
from typing import TextIO

from fog.io.base import PacketSource, PacketSourceError, RawFrame
from fog.protocol.enums import ParserFormat
from fog.protocol.packet import CSV_FIELDS


class CsvPacketSource(PacketSource):
    """Each emitted :class:`RawFrame` is a self-contained ``"header\\nrow"`` CSV snippet."""

    def __init__(self, path: Path) -> None:
        super().__init__()
        self._path = Path(path)
        self._fh: TextIO | None = None
        self._reader: csv.DictReader | None = None

    def connect(self) -> None:
        if not self._path.exists():
            raise PacketSourceError(f"CSV file not found: {self._path}")
        self._fh = self._path.open("r", newline="", encoding="utf-8")
        self._reader = csv.DictReader(self._fh)
        if self._reader.fieldnames is not None and list(self._reader.fieldnames) != list(CSV_FIELDS):
            raise PacketSourceError(f"CSV header {self._reader.fieldnames} does not match expected {list(CSV_FIELDS)}")
        self._connected = True

    def disconnect(self) -> None:
        if self._fh is not None:
            self._fh.close()
            self._fh = None
        self._reader = None
        self._connected = False

    def receive(self, timeout: float | None = None) -> RawFrame | None:
        if self._reader is None:
            raise RuntimeError("CsvPacketSource.receive() called before connect()")
        try:
            row = next(self._reader)
        except StopIteration:
            return None
        buf = io.StringIO()
        writer = csv.DictWriter(buf, fieldnames=CSV_FIELDS)
        writer.writeheader()
        writer.writerow(row)
        return RawFrame(data=buf.getvalue(), format_hint=ParserFormat.CSV)

    def send(self, data: bytes) -> None:
        return None


def write_csv_rows(path: Path, rows: list[dict[str, str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=CSV_FIELDS)
        writer.writeheader()
        for row in rows:
            writer.writerow(row)
