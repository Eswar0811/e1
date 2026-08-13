"""Strongly typed EH-CLAP v3 packet model.

Wire layout (big-endian, ``>``)::

    +----------+----------------------------------------------------+
    | bytes    | field                                              |
    +----------+----------------------------------------------------+
    | 1        | version                                            |
    | 2        | node_id                                            |
    | 1        | packet_type                                        |
    | 1        | auth_level                                         |
    | 4        | timestamp (unix epoch seconds)                     |
    | 4        | sequence_number                                    |
    | 8        | nonce                                              |
    | 2        | rssi (dBm * 10, signed)                            |
    | 2        | snr  (dB  * 10, signed)                            |
    | 2        | payload_length                                     |
    | N        | payload                                            |
    | 16       | auth_tag                                           |
    | 2        | crc16 (over every byte above)                      |
    +----------+----------------------------------------------------+
"""

from __future__ import annotations

import json
import struct
import time
from dataclasses import dataclass, field
from typing import Any

from fog.protocol.crc import crc16_ccitt
from fog.protocol.enums import AuthLevel, PacketType

PROTOCOL_VERSION = 3
NONCE_LEN = 8
AUTH_TAG_LEN = 16

CSV_FIELDS = (
    "version",
    "node_id",
    "packet_type",
    "auth_level",
    "timestamp",
    "sequence_number",
    "nonce",
    "payload",
    "auth_tag",
    "rssi",
    "snr",
    "crc",
)

_FIXED_PRE_PAYLOAD = struct.Struct(">BHBBII8shhH")
_TRAILER = struct.Struct(f">{AUTH_TAG_LEN}sH")


class PacketValidationError(ValueError):
    """Raised when a packet fails structural validation."""


class PacketDecodeError(ValueError):
    """Raised when raw bytes/JSON cannot be decoded into a Packet."""


@dataclass(slots=True)
class PacketMetadata:
    """Local, off-the-wire bookkeeping attached to a received packet."""

    arrival_time: float = field(default_factory=time.time)
    source_name: str = "unknown"
    raw_length: int = 0
    latency_ms: float | None = None
    energy: float | None = None
    ground_truth_attack: str | None = None
    notes: list[str] = field(default_factory=list)


@dataclass(slots=True)
class Packet:
    """A single EH-CLAP v3 protocol packet."""

    node_id: int
    packet_type: PacketType
    auth_level: AuthLevel
    timestamp: int
    sequence_number: int
    nonce: bytes
    payload: bytes
    auth_tag: bytes = b"\x00" * AUTH_TAG_LEN
    rssi: float = 0.0
    snr: float = 0.0
    version: int = PROTOCOL_VERSION
    crc: int = 0
    metadata: PacketMetadata = field(default_factory=PacketMetadata)

    # ------------------------------------------------------------------ #
    # Payload decoding
    # ------------------------------------------------------------------ #
    def decode_payload(self):
        """
        Decode application payload.

        Returns a dictionary if the payload is recognised,
        otherwise returns None.
        """
        if len(self.payload) == 0:
            return None

        try:
            return json.loads(self.payload.decode())
        except Exception:
            return {
                "raw_payload": self.payload.hex()
            }

    @property
    def payload_size(self):
        return len(self.payload)

    @property
    def is_empty(self):
        return len(self.payload) == 0

    def summary(self):
        return {
            "node": self.node_id,
            "seq": self.sequence_number,
            "rssi": self.rssi,
            "snr": self.snr,
            "payload_length": len(self.payload),
            "crc_ok": self.verifyCRC(),
        }

    # ------------------------------------------------------------------ #
    # Authentication
    # ------------------------------------------------------------------ #
    def signing_bytes(self) -> bytes:
        """Canonical bytes covered by the authentication tag.

        Excludes RSSI/SNR (measured by the receiving radio, not the sender),
        the CRC (computed after the tag) and the tag itself.
        """
        return (
            struct.pack(
                ">BHBBII8s",
                self.version,
                self.node_id,
                int(self.packet_type),
                int(self.auth_level),
                self.timestamp,
                self.sequence_number,
                self.nonce.ljust(NONCE_LEN, b"\x00")[:NONCE_LEN],
            )
            + self.payload
        )

    # ------------------------------------------------------------------ #
    # CRC
    # ------------------------------------------------------------------ #
    def _crc_body(self) -> bytes:
        return (
            _FIXED_PRE_PAYLOAD.pack(
                self.version,
                self.node_id,
                int(self.packet_type),
                int(self.auth_level),
                self.timestamp,
                self.sequence_number,
                self.nonce.ljust(NONCE_LEN, b"\x00")[:NONCE_LEN],
                round(self.rssi * 10),
                round(self.snr * 10),
                len(self.payload),
            )
            + self.payload
            + self.auth_tag.ljust(AUTH_TAG_LEN, b"\x00")[:AUTH_TAG_LEN]
        )

    def calculateCRC(self) -> int:
        return crc16_ccitt(self._crc_body())

    def verifyCRC(self) -> bool:
        return self.crc == self.calculateCRC()

    # ------------------------------------------------------------------ #
    # Validation
    # ------------------------------------------------------------------ #
    def validate(self) -> list[str]:
        """Return a list of validation error strings (empty == valid)."""
        errors: list[str] = []
        if self.version != PROTOCOL_VERSION:
            errors.append(f"unsupported protocol version {self.version} != {PROTOCOL_VERSION}")
        if not (0 <= self.node_id <= 0xFFFF):
            errors.append(f"node_id {self.node_id} out of range")
        if not (0 <= self.sequence_number <= 0xFFFFFFFF):
            errors.append(f"sequence_number {self.sequence_number} out of range")
        if len(self.nonce) != NONCE_LEN:
            errors.append(f"nonce must be {NONCE_LEN} bytes, got {len(self.nonce)}")
        if len(self.auth_tag) != AUTH_TAG_LEN:
            errors.append(f"auth_tag must be {AUTH_TAG_LEN} bytes, got {len(self.auth_tag)}")
        if len(self.payload) > 0xFFFF:
            errors.append("payload exceeds 65535 bytes")
        if not (-3276.8 <= self.rssi <= 3276.7):
            errors.append(f"rssi {self.rssi} out of encodable range")
        if not (-3276.8 <= self.snr <= 3276.7):
            errors.append(f"snr {self.snr} out of encodable range")
        try:
            PacketType(self.packet_type)
        except ValueError:
            errors.append(f"unknown packet_type {self.packet_type!r}")
        try:
            AuthLevel(self.auth_level)
        except ValueError:
            errors.append(f"unknown auth_level {self.auth_level!r}")
        return errors

    def is_valid(self) -> bool:
        return not self.validate()

    # ------------------------------------------------------------------ #
    # Binary (de)serialization
    # ------------------------------------------------------------------ #
    def serialize(self) -> bytes:
        # _crc_body() already ends with auth_tag (header + payload + auth_tag);
        # only the trailing CRC needs to be appended here.
        body = self._crc_body()
        crc = crc16_ccitt(body)
        self.crc = crc
        return body + struct.pack(">H", crc)

    def toBinary(self) -> bytes:
        return self.serialize()

    @classmethod
    def deserialize(cls, raw: bytes) -> Packet:
        min_len = _FIXED_PRE_PAYLOAD.size + _TRAILER.size
        if len(raw) < min_len:
            raise PacketDecodeError(f"truncated packet: {len(raw)} bytes < minimum {min_len}")
        try:
            (
                version,
                node_id,
                packet_type_raw,
                auth_level_raw,
                timestamp,
                sequence_number,
                nonce,
                rssi_raw,
                snr_raw,
                payload_length,
            ) = _FIXED_PRE_PAYLOAD.unpack_from(raw, 0)
        except struct.error as exc:
            raise PacketDecodeError(f"malformed header: {exc}") from exc

        offset = _FIXED_PRE_PAYLOAD.size
        expected_total = offset + payload_length + _TRAILER.size
        if len(raw) < expected_total:
            raise PacketDecodeError(f"length mismatch: expected {expected_total} bytes, got {len(raw)}")
        payload = raw[offset : offset + payload_length]
        offset += payload_length
        auth_tag, crc = _TRAILER.unpack_from(raw, offset)

        try:
            packet_type = PacketType(packet_type_raw)
        except ValueError as exc:
            raise PacketDecodeError(f"unknown packet type 0x{packet_type_raw:02x}") from exc
        try:
            auth_level = AuthLevel(auth_level_raw)
        except ValueError as exc:
            raise PacketDecodeError(f"unknown auth level 0x{auth_level_raw:02x}") from exc

        packet = cls(
            node_id=node_id,
            packet_type=packet_type,
            auth_level=auth_level,
            timestamp=timestamp,
            sequence_number=sequence_number,
            nonce=nonce,
            payload=payload,
            auth_tag=auth_tag,
            rssi=rssi_raw / 10.0,
            snr=snr_raw / 10.0,
            version=version,
            crc=crc,
        )
        packet.metadata.raw_length = len(raw)
        return packet

    @classmethod
    def fromBinary(cls, raw: bytes) -> Packet:
        return cls.deserialize(raw)

    # ------------------------------------------------------------------ #
    # JSON (de)serialization
    # ------------------------------------------------------------------ #
    def toJSON(self) -> str:
        # decoded_payload is JSON-export-only: _to_jsonable() also backs the
        # CSV writer (fog/io/csv_source.py's DictWriter with a fixed
        # fieldnames=CSV_FIELDS), which raises on any key outside that set.
        data = self._to_jsonable()
        data["decoded_payload"] = self.decode_payload()
        return json.dumps(data)

    def _to_jsonable(self) -> dict[str, Any]:
        return {
            "version": self.version,
            "node_id": self.node_id,
            "packet_type": self.packet_type.name,
            "auth_level": self.auth_level.name,
            "timestamp": self.timestamp,
            "sequence_number": self.sequence_number,
            "nonce": self.nonce.hex(),
            "payload": self.payload.hex(),
            "auth_tag": self.auth_tag.hex(),
            "rssi": self.rssi,
            "snr": self.snr,
            "crc": self.crc,
        }

    @classmethod
    def fromJSON(cls, data: str | dict[str, Any]) -> Packet:
        obj = json.loads(data) if isinstance(data, str) else data
        try:
            packet = cls(
                node_id=int(obj["node_id"]),
                packet_type=(
                    PacketType[obj["packet_type"]]
                    if isinstance(obj["packet_type"], str)
                    else PacketType(obj["packet_type"])
                ),
                auth_level=(
                    AuthLevel[obj["auth_level"]] if isinstance(obj["auth_level"], str) else AuthLevel(obj["auth_level"])
                ),
                timestamp=int(obj["timestamp"]),
                sequence_number=int(obj["sequence_number"]),
                nonce=bytes.fromhex(obj["nonce"]),
                payload=bytes.fromhex(obj["payload"]),
                auth_tag=bytes.fromhex(obj.get("auth_tag", "00" * AUTH_TAG_LEN)),
                rssi=float(obj.get("rssi", 0.0)),
                snr=float(obj.get("snr", 0.0)),
                version=int(obj.get("version", PROTOCOL_VERSION)),
            )
        except (KeyError, TypeError, ValueError) as exc:
            raise PacketDecodeError(f"invalid packet JSON: {exc}") from exc
        if "crc" in obj:
            packet.crc = int(obj["crc"])
        else:
            packet.crc = packet.calculateCRC()
        return packet

    # ------------------------------------------------------------------ #
    # Human-readable rendering
    # ------------------------------------------------------------------ #
    def prettyPrint(self) -> str:
        decoded = self.decode_payload()

        lines = [
            "Packet {",
            f"  version          : {self.version}",
            f"  node_id          : {self.node_id}",
            f"  packet_type      : {self.packet_type.name} (0x{int(self.packet_type):02x})",
            f"  auth_level       : {self.auth_level.name} (0x{int(self.auth_level):02x})",
            f"  timestamp        : {self.timestamp}",
            f"  sequence_number  : {self.sequence_number}",
            f"  nonce            : {self.nonce.hex()}",
        ]
        if decoded:
            lines.append(f"  decoded_payload  : {decoded}")
        else:
            lines.append(f"  payload          : {self.payload.hex()}")
        lines += [
            f"  auth_tag         : {self.auth_tag.hex()}",
            f"  crc              : 0x{self.crc:04x} (valid={self.verifyCRC()})",
            f"  rssi / snr       : {self.rssi:.1f} dBm / {self.snr:.1f} dB",
            "}",
        ]
        return "\n".join(lines)

    def hexDump(self) -> str:
        raw = self.serialize()
        lines = []
        for offset in range(0, len(raw), 16):
            chunk = raw[offset : offset + 16]
            hex_part = " ".join(f"{b:02x}" for b in chunk)
            ascii_part = "".join(chr(b) if 32 <= b < 127 else "." for b in chunk)
            lines.append(f"{offset:08x}  {hex_part:<47}  |{ascii_part}|")
        return "\n".join(lines)
