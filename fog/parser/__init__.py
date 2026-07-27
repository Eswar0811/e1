"""Packet parsing: binary/JSON/CSV decoders, auto-detection, structured errors."""

from fog.parser.auto_detect import detect_format
from fog.parser.base import PacketParser, ParseResult
from fog.parser.errors import (
    AuthMismatchError,
    CrcMismatchError,
    LengthMismatchError,
    MalformedPacketError,
    ParseErrorInfo,
    ParserError,
    TruncatedPacketError,
    UnknownFormatError,
    UnknownPacketTypeError,
    VersionMismatchError,
)

__all__ = [
    "AuthMismatchError",
    "CrcMismatchError",
    "LengthMismatchError",
    "MalformedPacketError",
    "PacketParser",
    "ParseErrorInfo",
    "ParseResult",
    "ParserError",
    "TruncatedPacketError",
    "UnknownFormatError",
    "UnknownPacketTypeError",
    "VersionMismatchError",
    "detect_format",
]
