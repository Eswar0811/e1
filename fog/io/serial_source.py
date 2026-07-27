"""Real LoRa/UART transport, via pyserial.

This is the only file that needs the physical board plugged in. Everything
above :class:`PacketSource` is identical whether packets arrive from here or
from the simulator — flip ``source.type: serial`` in ``config.yaml`` and set
``source.params.port`` and this class takes over with zero other changes.

Framing matches :class:`fog.io.binary_file_source.BinaryFilePacketSource`:
``<uint16 big-endian length><that many bytes>``.
"""

from __future__ import annotations

import struct

from fog.io.base import PacketSource, PacketSourceError, RawFrame
from fog.protocol.enums import ParserFormat

_LEN_STRUCT = struct.Struct(">H")

try:
    import serial as _pyserial
except ImportError:  # pragma: no cover - exercised only when pyserial is absent
    _pyserial = None


class SerialPacketSource(PacketSource):
    def __init__(self, port: str, baudrate: int = 115200, timeout_s: float = 1.0) -> None:
        super().__init__()
        self._port = port
        self._baudrate = baudrate
        self._timeout_s = timeout_s
        self._serial = None

    def connect(self) -> None:
        if _pyserial is None:
            raise PacketSourceError("pyserial is not installed; run `pip install pyserial` to use SerialPacketSource")
        try:
            self._serial = _pyserial.Serial(port=self._port, baudrate=self._baudrate, timeout=self._timeout_s)
        except _pyserial.SerialException as exc:
            raise PacketSourceError(f"failed to open serial port {self._port}: {exc}") from exc
        self._connected = True

    def disconnect(self) -> None:
        if self._serial is not None:
            self._serial.close()
            self._serial = None
        self._connected = False

    def receive(self, timeout: float | None = None) -> RawFrame | None:
        if self._serial is None:
            raise RuntimeError("SerialPacketSource.receive() called before connect()")
        if timeout is not None:
            self._serial.timeout = timeout
        len_bytes = self._serial.read(_LEN_STRUCT.size)
        if len(len_bytes) < _LEN_STRUCT.size:
            return None  # timeout, no frame available
        (length,) = _LEN_STRUCT.unpack(len_bytes)
        payload = self._serial.read(length)
        if len(payload) < length:
            return None  # partial frame; caller may retry
        return RawFrame(data=payload, format_hint=ParserFormat.BINARY, source_meta={"port": self._port})

    def send(self, data: bytes) -> None:
        if self._serial is None:
            raise RuntimeError("SerialPacketSource.send() called before connect()")
        self._serial.write(_LEN_STRUCT.pack(len(data)) + data)
