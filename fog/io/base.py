"""Abstract packet source.

Every transport (simulation, files, serial hardware, replay) implements
this same interface. Nothing above this layer (parser, auth, replay
protection, processor, database, dashboard...) is allowed to know which
concrete source is active — see ``fog/io/factory.py`` and
``config/config.yaml``'s ``source`` block.
"""

from __future__ import annotations

import json
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from types import TracebackType
from typing import Any

from fog.protocol.enums import ParserFormat


@dataclass(slots=True)
class RawFrame:
    """A single unparsed frame handed up from a :class:`PacketSource`."""

    data: bytes | str
    format_hint: ParserFormat = ParserFormat.UNKNOWN
    received_at: float = field(default_factory=time.time)
    source_meta: dict[str, Any] = field(default_factory=dict)

    def to_capture_line(self, relative_t: float) -> str:
        """Serialize to one line of a session-capture JSONL file (see ReplayPacketSource)."""
        is_bytes = isinstance(self.data, bytes)
        record = {
            "t": relative_t,
            "format_hint": self.format_hint.name,
            "is_bytes": is_bytes,
            "data": self.data.hex() if is_bytes else self.data,
            "source_meta": self.source_meta,
        }
        return json.dumps(record)

    @classmethod
    def from_capture_line(cls, line: str) -> tuple[float, RawFrame]:
        record = json.loads(line)
        data: bytes | str = bytes.fromhex(record["data"]) if record["is_bytes"] else record["data"]
        frame = cls(
            data=data,
            format_hint=ParserFormat[record["format_hint"]],
            source_meta=record.get("source_meta", {}),
        )
        return record["t"], frame


class PacketSourceError(RuntimeError):
    """Raised for connection / transport failures in a PacketSource."""


class PacketSource(ABC):
    """Abstract base class for anything that can produce/consume raw frames."""

    def __init__(self) -> None:
        self._connected = False

    @property
    def is_connected(self) -> bool:
        return self._connected

    @abstractmethod
    def connect(self) -> None:
        """Open the underlying transport."""

    @abstractmethod
    def disconnect(self) -> None:
        """Close the underlying transport."""

    @abstractmethod
    def receive(self, timeout: float | None = None) -> RawFrame | None:
        """Return the next available frame, or ``None`` on timeout/EOF."""

    @abstractmethod
    def send(self, data: bytes) -> None:
        """Transmit raw bytes (e.g. an ACK) back down the source, if supported."""

    def __enter__(self) -> PacketSource:
        self.connect()
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.disconnect()

    def __iter__(self) -> PacketSource:
        return self

    def __next__(self) -> RawFrame:
        frame = self.receive()
        if frame is None:
            raise StopIteration
        return frame
