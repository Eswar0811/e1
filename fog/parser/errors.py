"""Structured parser errors — every failure mode from Phase B3 gets its own type."""

from __future__ import annotations

from dataclasses import dataclass


class ParserError(ValueError):
    """Base class for every packet-parsing failure."""

    category: str = "parser_error"


class MalformedPacketError(ParserError):
    category = "malformed"


class TruncatedPacketError(ParserError):
    category = "truncated"


class VersionMismatchError(ParserError):
    category = "version_mismatch"


class CrcMismatchError(ParserError):
    category = "crc_mismatch"


class LengthMismatchError(ParserError):
    category = "length_mismatch"


class AuthMismatchError(ParserError):
    category = "auth_mismatch"


class UnknownPacketTypeError(ParserError):
    category = "unknown_packet_type"


class UnknownFormatError(ParserError):
    category = "unknown_format"


@dataclass(slots=True)
class ParseErrorInfo:
    """Detailed, serializable description of a parse failure."""

    category: str
    message: str
    raw_excerpt: str

    def as_dict(self) -> dict[str, str]:
        return {"category": self.category, "message": self.message, "raw_excerpt": self.raw_excerpt}
