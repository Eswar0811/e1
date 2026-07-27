"""Top-level packet parser: dispatches to the binary/JSON/CSV decoders,
auto-detecting format when the source didn't already tell us.
"""

from __future__ import annotations

from dataclasses import dataclass

from fog.io.base import RawFrame
from fog.parser.auto_detect import detect_format
from fog.parser.binary_parser import parse_binary
from fog.parser.csv_parser import parse_csv
from fog.parser.errors import ParseErrorInfo, ParserError, UnknownFormatError
from fog.parser.json_parser import parse_json
from fog.protocol.enums import ParserFormat
from fog.protocol.packet import Packet

_EXCERPT_LEN = 120


@dataclass(slots=True)
class ParseResult:
    packet: Packet | None
    error: ParseErrorInfo | None
    format_used: ParserFormat
    frame: RawFrame

    @property
    def ok(self) -> bool:
        return self.packet is not None and self.error is None


def _excerpt(data: bytes | str) -> str:
    if isinstance(data, bytes):
        return data[:_EXCERPT_LEN].hex()
    return data[:_EXCERPT_LEN]


class PacketParser:
    """Stateless dispatcher: :meth:`parse` never raises — errors come back typed."""

    def parse(self, frame: RawFrame) -> ParseResult:
        fmt = frame.format_hint
        if fmt == ParserFormat.UNKNOWN:
            fmt = detect_format(frame.data)

        try:
            if fmt == ParserFormat.BINARY:
                if not isinstance(frame.data, bytes):
                    raise UnknownFormatError("binary format requires bytes payload")
                packet = parse_binary(frame.data)
            elif fmt == ParserFormat.JSON:
                packet = parse_json(frame.data)
            elif fmt == ParserFormat.CSV:
                packet = parse_csv(frame.data)  # type: ignore[arg-type]
            else:
                raise UnknownFormatError("could not determine packet format")
        except ParserError as exc:
            error = ParseErrorInfo(category=exc.category, message=str(exc), raw_excerpt=_excerpt(frame.data))
            return ParseResult(packet=None, error=error, format_used=fmt, frame=frame)

        return ParseResult(packet=packet, error=None, format_used=fmt, frame=frame)
