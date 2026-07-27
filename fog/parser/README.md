# fog/parser

Turns a `RawFrame` (bytes or text, from any `PacketSource`) into a `Packet`,
or a precisely categorized error.

- `base.py` — `PacketParser.parse(frame) -> ParseResult`. Never raises;
  `ParseResult.error` carries a `category` + `message` + hex/text excerpt.
- `binary_parser.py`, `json_parser.py`, `csv_parser.py` — one decoder per
  format, each checking structure, protocol version, and CRC
- `auto_detect.py` — `detect_format()`, used when `frame.format_hint` is
  `UNKNOWN` (a source that can't tell the format up front)
- `errors.py` — one exception type per failure mode: `TruncatedPacketError`,
  `MalformedPacketError`, `VersionMismatchError`, `CrcMismatchError`,
  `LengthMismatchError`, `UnknownPacketTypeError`, `UnknownFormatError`

Authentication-level failures (bad tag, bad key, stale timestamp, replay)
are *not* parser errors — a structurally valid packet that merely fails to
authenticate parses successfully and is rejected later, by `fog/auth/` and
`fog/replay/`.

## Example

```python
from fog.io.base import RawFrame
from fog.parser import PacketParser
from fog.protocol.enums import ParserFormat

result = PacketParser().parse(RawFrame(data=raw_bytes, format_hint=ParserFormat.BINARY))
if result.ok:
    print(result.packet.node_id)
else:
    print(result.error.category, result.error.message)
```

## Tests

`fog/tests/test_parser.py`
