"""Decodes a JSON object (as produced by ``Packet.toJSON()``) into a :class:`Packet`."""

from __future__ import annotations

import json

from fog.parser.errors import CrcMismatchError, MalformedPacketError, VersionMismatchError
from fog.protocol.packet import PROTOCOL_VERSION, Packet, PacketDecodeError


def parse_json(data: str | dict) -> Packet:
    try:
        packet = Packet.fromJSON(data)
    except json.JSONDecodeError as exc:
        raise MalformedPacketError(f"invalid JSON: {exc}") from exc
    except PacketDecodeError as exc:
        raise MalformedPacketError(str(exc)) from exc

    if packet.version != PROTOCOL_VERSION:
        raise VersionMismatchError(f"packet version {packet.version} != supported {PROTOCOL_VERSION}")

    if not packet.verifyCRC():
        raise CrcMismatchError(
            f"CRC mismatch: packet claims 0x{packet.crc:04x}, computed 0x{packet.calculateCRC():04x}"
        )

    return packet
