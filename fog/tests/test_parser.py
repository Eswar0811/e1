from __future__ import annotations

from fog.io.base import RawFrame
from fog.io.csv_source import write_csv_rows
from fog.parser import PacketParser, detect_format
from fog.protocol.enums import ParserFormat
from fog.protocol.packet import CSV_FIELDS
from fog.tests.conftest import make_signed_packet


def test_parse_binary_success():
    packet = make_signed_packet()
    frame = RawFrame(data=packet.serialize(), format_hint=ParserFormat.BINARY)
    result = PacketParser().parse(frame)
    assert result.ok
    assert result.packet.node_id == packet.node_id


def test_parse_binary_crc_mismatch():
    packet = make_signed_packet()
    raw = bytearray(packet.serialize())
    raw[5] ^= 0xFF  # corrupt a header/payload byte without touching length
    frame = RawFrame(data=bytes(raw), format_hint=ParserFormat.BINARY)
    result = PacketParser().parse(frame)
    assert not result.ok
    assert result.error.category == "crc_mismatch"


def test_parse_binary_truncated():
    packet = make_signed_packet()
    frame = RawFrame(data=packet.serialize()[:5], format_hint=ParserFormat.BINARY)
    result = PacketParser().parse(frame)
    assert not result.ok
    assert result.error.category == "truncated"


def test_parse_json_success():
    packet = make_signed_packet()
    frame = RawFrame(data=packet.toJSON(), format_hint=ParserFormat.JSON)
    result = PacketParser().parse(frame)
    assert result.ok
    assert result.packet.sequence_number == packet.sequence_number


def test_parse_json_malformed():
    frame = RawFrame(data="{not valid json", format_hint=ParserFormat.JSON)
    result = PacketParser().parse(frame)
    assert not result.ok
    assert result.error.category == "malformed"


def test_parse_csv_success(tmp_path):
    packet = make_signed_packet()
    row = packet._to_jsonable()
    write_csv_rows(tmp_path / "session.csv", [row])
    lines = (tmp_path / "session.csv").read_text().splitlines(keepends=True)
    csv_text = "".join(lines)
    frame = RawFrame(data=csv_text, format_hint=ParserFormat.CSV)
    result = PacketParser().parse(frame)
    assert result.ok
    assert result.packet.node_id == packet.node_id


def test_parse_csv_bad_header():
    bad_csv = "a,b,c\n1,2,3\n"
    frame = RawFrame(data=bad_csv, format_hint=ParserFormat.CSV)
    result = PacketParser().parse(frame)
    assert not result.ok
    assert result.error.category == "malformed"


def test_auto_detect_binary():
    assert detect_format(b"\x00\x01\x02") == ParserFormat.BINARY


def test_auto_detect_json():
    packet = make_signed_packet()
    assert detect_format(packet.toJSON()) == ParserFormat.JSON


def test_auto_detect_csv():
    header = ",".join(CSV_FIELDS)
    assert detect_format(f"{header}\n1,2,3\n") == ParserFormat.CSV


def test_auto_detect_unknown_format():
    frame = RawFrame(data="not json, not csv header", format_hint=ParserFormat.UNKNOWN)
    result = PacketParser().parse(frame)
    assert not result.ok
    assert result.error.category == "unknown_format"


def test_parse_binary_unknown_packet_type():
    packet = make_signed_packet()
    raw = bytearray(packet.serialize())
    raw[3] = 0xEE  # packet_type byte (offset: version(1)+node_id(2)=3)
    frame = RawFrame(data=bytes(raw), format_hint=ParserFormat.BINARY)
    result = PacketParser().parse(frame)
    assert not result.ok
    assert result.error.category == "unknown_packet_type"
