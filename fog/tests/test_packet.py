from __future__ import annotations

from fog.protocol.enums import AuthLevel, PacketType
from fog.protocol.packet import Packet, PacketDecodeError
from fog.tests.conftest import make_signed_packet


def test_serialize_deserialize_roundtrip():
    original = make_signed_packet(sequence_number=42, payload=b"sensor-reading-0001")
    raw = original.serialize()
    restored = Packet.deserialize(raw)

    assert restored.node_id == original.node_id
    assert restored.sequence_number == 42
    assert restored.payload == b"sensor-reading-0001"
    assert restored.auth_tag == original.auth_tag
    assert restored.crc == original.crc
    assert restored.verifyCRC()
    assert not restored.validate()


def test_crc_detects_tampering():
    packet = make_signed_packet()
    raw = bytearray(packet.serialize())
    raw[-3] ^= 0xFF  # flip a payload/tag byte, leave CRC untouched
    tampered = Packet.deserialize(bytes(raw))
    assert not tampered.verifyCRC()


def test_truncated_frame_raises():
    packet = make_signed_packet()
    raw = packet.serialize()
    try:
        Packet.deserialize(raw[:10])
        assert False, "expected PacketDecodeError"
    except PacketDecodeError as exc:
        assert "truncated" in str(exc)


def test_length_mismatch_raises():
    packet = make_signed_packet(payload=b"x" * 20)
    raw = packet.serialize()
    # Drop the last 5 bytes (part of the trailer) — payload_length in the
    # header now claims more bytes than are actually present.
    truncated = raw[:-5]
    try:
        Packet.deserialize(truncated)
        assert False, "expected PacketDecodeError"
    except PacketDecodeError as exc:
        assert "length mismatch" in str(exc)


def test_json_roundtrip():
    original = make_signed_packet(sequence_number=7, payload=b"abc123")
    restored = Packet.fromJSON(original.toJSON())
    assert restored.node_id == original.node_id
    assert restored.sequence_number == 7
    assert restored.payload == b"abc123"
    assert restored.crc == original.crc
    assert restored.verifyCRC()


def test_validate_flags_bad_nonce_length():
    packet = make_signed_packet()
    packet.nonce = b"short"
    errors = packet.validate()
    assert any("nonce" in e for e in errors)


def test_validate_flags_unsupported_version():
    packet = make_signed_packet()
    packet.version = 99
    errors = packet.validate()
    assert any("version" in e for e in errors)


def test_pretty_print_and_hexdump_are_strings_and_dont_raise():
    packet = make_signed_packet()
    assert "Packet {" in packet.prettyPrint()
    dump = packet.hexDump()
    assert len(dump.splitlines()) > 0
    assert all(len(line) > 0 for line in dump.splitlines())


def test_calculate_and_verify_crc_are_consistent():
    packet = make_signed_packet()
    packet.serialize()
    assert packet.crc == packet.calculateCRC()
    assert packet.verifyCRC()


def test_packet_type_and_auth_level_enums_roundtrip_through_binary():
    packet = make_signed_packet(packet_type=PacketType.HEARTBEAT)
    packet.auth_level = AuthLevel.NONE
    packet.auth_tag = b"\x00" * 16
    raw = packet.serialize()
    restored = Packet.deserialize(raw)
    assert restored.packet_type == PacketType.HEARTBEAT
    assert restored.auth_level == AuthLevel.NONE
