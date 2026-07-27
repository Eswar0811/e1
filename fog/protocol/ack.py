"""Generates response packets (ACK / NACK / RETRY / ...) for received packets."""

from __future__ import annotations

import struct
import time
from dataclasses import dataclass

from fog.protocol.enums import AuthLevel, AuthResult, PacketType
from fog.protocol.packet import Packet

_RESULT_TO_TYPE: dict[AuthResult, PacketType] = {
    AuthResult.AUTH_SUCCESS: PacketType.ACK,
    AuthResult.AUTH_FAIL: PacketType.AUTH_FAILURE,
    AuthResult.AUTH_INVALID_KEY: PacketType.AUTH_FAILURE,
    AuthResult.AUTH_TIMEOUT: PacketType.RETRY,
    AuthResult.AUTH_REPLAY: PacketType.REPLAY_DETECTED,
    AuthResult.AUTH_BAD_NONCE: PacketType.NACK,
    AuthResult.AUTH_BAD_SEQUENCE: PacketType.NACK,
    AuthResult.AUTH_BAD_PACKET: PacketType.INVALID_PACKET,
}


@dataclass(slots=True)
class AckGenerator:
    """Builds a response packet for a processed inbound packet."""

    fog_node_id: int
    auth_level: AuthLevel = AuthLevel.NONE

    def response_type_for(self, auth_result: AuthResult, crc_ok: bool = True) -> PacketType:
        if not crc_ok:
            return PacketType.BAD_CRC
        return _RESULT_TO_TYPE.get(auth_result, PacketType.INVALID_PACKET)

    def generate(
        self,
        original: Packet,
        auth_result: AuthResult,
        crc_ok: bool = True,
        sequence_number: int = 0,
    ) -> Packet:
        response_type = self.response_type_for(auth_result, crc_ok)
        payload = struct.pack(">IB", original.sequence_number, int(auth_result))
        return Packet(
            node_id=original.node_id,
            packet_type=response_type,
            auth_level=self.auth_level,
            timestamp=int(time.time()),
            sequence_number=sequence_number,
            nonce=b"\x00" * 8,
            payload=payload,
            auth_tag=b"\x00" * 16,
        )

    def generate_invalid(self, node_id: int, sequence_number: int = 0) -> Packet:
        """Build an INVALID_PACKET response when no valid inbound packet could be parsed."""
        return Packet(
            node_id=node_id,
            packet_type=PacketType.INVALID_PACKET,
            auth_level=self.auth_level,
            timestamp=int(time.time()),
            sequence_number=sequence_number,
            nonce=b"\x00" * 8,
            payload=b"",
            auth_tag=b"\x00" * 16,
        )
