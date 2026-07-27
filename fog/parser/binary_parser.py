"""Decodes the raw binary wire format into a :class:`Packet`, with precise error categories."""

from __future__ import annotations

from fog.parser.errors import (
    CrcMismatchError,
    LengthMismatchError,
    MalformedPacketError,
    TruncatedPacketError,
    UnknownPacketTypeError,
    VersionMismatchError,
)
from fog.protocol.packet import PROTOCOL_VERSION, Packet, PacketDecodeError


def parse_binary(data: bytes) -> Packet:
    try:
        packet = Packet.deserialize(data)
    except PacketDecodeError as exc:
        message = str(exc)
        if "truncated" in message:
            raise TruncatedPacketError(message) from exc
        if "length mismatch" in message:
            raise LengthMismatchError(message) from exc
        if "unknown packet type" in message or "unknown auth level" in message:
            raise UnknownPacketTypeError(message) from exc
        raise MalformedPacketError(message) from exc

    if packet.version != PROTOCOL_VERSION:
        raise VersionMismatchError(f"packet version {packet.version} != supported {PROTOCOL_VERSION}")

    if not packet.verifyCRC():
        raise CrcMismatchError(
            f"CRC mismatch: packet claims 0x{packet.crc:04x}, computed 0x{packet.calculateCRC():04x}"
        )

    return packet
