"""Best-effort wire-format detection, used when a source can't tell us up front."""

from __future__ import annotations

import json

from fog.protocol.enums import ParserFormat
from fog.protocol.packet import CSV_FIELDS


def detect_format(data: bytes | str) -> ParserFormat:
    if isinstance(data, bytes):
        return ParserFormat.BINARY

    stripped = data.strip()
    if not stripped:
        return ParserFormat.UNKNOWN

    if stripped.startswith("{"):
        try:
            json.loads(stripped)
            return ParserFormat.JSON
        except json.JSONDecodeError:
            pass

    first_line = stripped.splitlines()[0]
    header_fields = [field.strip() for field in first_line.split(",")]
    if header_fields == list(CSV_FIELDS):
        return ParserFormat.CSV

    return ParserFormat.UNKNOWN
