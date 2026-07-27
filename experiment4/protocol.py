"""Experiment 4's packet payload convention, layered on top of the
*unmodified* ``fog.protocol.Packet`` envelope.

No field is added to :class:`fog.protocol.packet.Packet` and no byte in its
wire layout changes -- see that module's docstring. Everything
mode-specific rides inside the existing, already variable-length
``payload`` field, using the 16-byte ``auth_tag`` field for its intended
purpose (an AEAD tag fits it exactly) and the existing
``AuthLevel.PUF_ECDH_ASCON``/``PUF_ASCON``/``LIGHTWEIGHT`` values
(``fog/protocol/enums.py``) to tell the fog which mode a packet uses --
exactly the field the packet format's own header comment says
``auth_level`` is for.

Payload layout, all modes::

    +--------+---------+---------+------------------------------+
    | bytes  | field                                             |
    +--------+---------+---------+------------------------------+
    | 12     | telemetry block: >fff (voltage_v, current_a, power_w) |
    | N      | mode-specific trailer (see below)                 |
    +--------+----------------------------------------------------+

FULL/NORMAL: the 12-byte telemetry block is ASCON-128 ciphertext (encrypts
the plaintext ``>fff`` triple); ``auth_tag`` carries the real ASCON tag.
LIGHT: the block is plaintext ``>fff``; ``auth_tag`` is unused (all zero).

Trailer: empty for ordinary DATA packets. For a FULL-mode
``PacketType.KEY_EXCHANGE`` packet (session establishment, sent once before
the first DATA packet of a session), the trailer is the sender's ephemeral
ECDH public key (65 bytes, SEC1 uncompressed point) -- cleartext, since
public keys are not secret; the reply is a KEY_EXCHANGE packet of the same
shape carrying the fog's ephemeral public key.
"""

from __future__ import annotations

import struct
from enum import IntEnum, unique

from fog.protocol.enums import AuthLevel

TELEMETRY_STRUCT = struct.Struct(">fff")
TELEMETRY_LEN = TELEMETRY_STRUCT.size  # 12 bytes


@unique
class AuthMode(IntEnum):
    """Experiment 4's three energy-adaptive authentication tiers."""

    FULL = 0
    NORMAL = 1
    LIGHT = 2

    @property
    def auth_level(self) -> AuthLevel:
        return _MODE_TO_LEVEL[self]

    @classmethod
    def from_auth_level(cls, level: AuthLevel) -> AuthMode:
        try:
            return _LEVEL_TO_MODE[level]
        except KeyError as exc:
            raise ValueError(f"{level!r} is not an Experiment 4 auth level") from exc


_MODE_TO_LEVEL = {
    AuthMode.FULL: AuthLevel.PUF_ECDH_ASCON,
    AuthMode.NORMAL: AuthLevel.PUF_ASCON,
    AuthMode.LIGHT: AuthLevel.LIGHTWEIGHT,
}
_LEVEL_TO_MODE = {level: mode for mode, level in _MODE_TO_LEVEL.items()}


def pack_telemetry(voltage_v: float, current_a: float, power_w: float) -> bytes:
    return TELEMETRY_STRUCT.pack(voltage_v, current_a, power_w)


def unpack_telemetry(data: bytes) -> tuple[float, float, float]:
    if len(data) < TELEMETRY_LEN:
        raise ValueError(f"telemetry block must be >= {TELEMETRY_LEN} bytes, got {len(data)}")
    return TELEMETRY_STRUCT.unpack(data[:TELEMETRY_LEN])


def ascon_nonce(packet_nonce: bytes, node_id: int, sequence_number: int) -> bytes:
    """Expand the wire packet's 8-byte nonce to ASCON-128's required 16
    bytes: ``nonce(8) || sequence_number(4, BE) || node_id(2, BE) || 0x0000``.
    Deterministic and unique per (node, sequence_number, nonce) triple, so
    both sides compute the identical ASCON nonce without sending extra bytes.
    """
    if len(packet_nonce) != 8:
        raise ValueError(f"packet nonce must be 8 bytes, got {len(packet_nonce)}")
    return packet_nonce + struct.pack(">IH", sequence_number & 0xFFFFFFFF, node_id & 0xFFFF) + b"\x00\x00"


def associated_data(*, version: int, node_id: int, packet_type: int, auth_level: int, timestamp: int) -> bytes:
    """Header fields authenticated by ASCON but not encrypted -- deliberately
    independent of :meth:`fog.protocol.packet.Packet.signing_bytes`, which
    appends ``payload`` (here, ciphertext) and is only meaningful for the
    HMAC modes.
    """
    return struct.pack(">BHBBI", version, node_id, packet_type, auth_level, timestamp)
