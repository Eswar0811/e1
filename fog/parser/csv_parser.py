"""Decodes a self-contained ``"header\\nrow"`` CSV snippet into a :class:`Packet`."""

from __future__ import annotations

import csv
import io

from fog.parser.errors import CrcMismatchError, MalformedPacketError, TruncatedPacketError, VersionMismatchError
from fog.protocol.packet import CSV_FIELDS, PROTOCOL_VERSION, Packet, PacketDecodeError


def parse_csv(data: str) -> Packet:
    reader = csv.DictReader(io.StringIO(data))
    if reader.fieldnames is None or list(reader.fieldnames) != list(CSV_FIELDS):
        raise MalformedPacketError(f"CSV header {reader.fieldnames} does not match expected {list(CSV_FIELDS)}")

    try:
        row = next(reader)
    except StopIteration as exc:
        raise TruncatedPacketError("CSV snippet has a header but no data row") from exc

    try:
        packet = Packet.fromJSON(row)
    except PacketDecodeError as exc:
        raise MalformedPacketError(str(exc)) from exc

    if packet.version != PROTOCOL_VERSION:
        raise VersionMismatchError(f"packet version {packet.version} != supported {PROTOCOL_VERSION}")

    if not packet.verifyCRC():
        raise CrcMismatchError(
            f"CRC mismatch: packet claims 0x{packet.crc:04x}, computed 0x{packet.calculateCRC():04x}"
        )

    return packet
