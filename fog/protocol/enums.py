"""Enumerations shared across the EH-CLAP v3 wire protocol."""

from __future__ import annotations

from enum import IntEnum, unique


@unique
class PacketType(IntEnum):
    """Type of a packet on the wire."""

    DATA = 0x01
    ACK = 0x02
    NACK = 0x03
    RETRY = 0x04
    AUTH_FAILURE = 0x05
    REPLAY_DETECTED = 0x06
    BAD_CRC = 0x07
    INVALID_PACKET = 0x08
    HEARTBEAT = 0x09
    KEY_EXCHANGE = 0x0A


@unique
class AuthLevel(IntEnum):
    """Authentication scheme applied to a packet's payload.

    The 0x1x range is Experiment 4's (energy-adaptive authentication)
    three-tier scheme, additive to the original 0x0x values so any packet
    or test fixture serialized against the earlier scheme still decodes
    unchanged -- see experiment4/README.md.
    """

    NONE = 0x00
    HMAC_SHA256 = 0x01
    AES_GCM = 0x02

    PUF_ECDH_ASCON = 0x10
    """FULL mode: SRAM-PUF-authenticated ECDH key exchange + ASCON-128 AEAD."""
    PUF_ASCON = 0x11
    """NORMAL mode: ASCON-128 AEAD under a static PUF-derived key, no ECDH."""
    LIGHTWEIGHT = 0x12
    """LIGHT mode: device ID + sequence number + CRC + replay protection only."""


@unique
class AuthResult(IntEnum):
    """Outcome of running a packet through the authentication engine."""

    AUTH_SUCCESS = 0
    AUTH_FAIL = 1
    AUTH_TIMEOUT = 2
    AUTH_REPLAY = 3
    AUTH_INVALID_KEY = 4
    AUTH_BAD_PACKET = 5
    AUTH_BAD_NONCE = 6
    AUTH_BAD_SEQUENCE = 7


@unique
class AuthState(IntEnum):
    """States of the authentication state machine."""

    IDLE = 0
    RECEIVED = 1
    VALIDATING_INTEGRITY = 2
    VALIDATING_TIMESTAMP = 3
    VALIDATING_NONCE = 4
    VALIDATING_SEQUENCE = 5
    VERIFYING_TAG = 6
    CHECKING_REPLAY = 7
    SUCCESS = 8
    FAILED = 9


@unique
class ParserFormat(IntEnum):
    """Wire formats understood by the packet parser."""

    BINARY = 0
    JSON = 1
    CSV = 2
    UNKNOWN = 99
