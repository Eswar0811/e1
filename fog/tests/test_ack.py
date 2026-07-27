from __future__ import annotations

from fog.protocol.ack import AckGenerator
from fog.protocol.enums import AuthResult, PacketType
from fog.tests.conftest import make_signed_packet


def test_ack_generator_maps_success_to_ack():
    gen = AckGenerator(fog_node_id=1)
    ack = gen.generate(make_signed_packet(), AuthResult.AUTH_SUCCESS)
    assert ack.packet_type == PacketType.ACK


def test_ack_generator_maps_replay_to_replay_detected():
    gen = AckGenerator(fog_node_id=1)
    ack = gen.generate(make_signed_packet(), AuthResult.AUTH_REPLAY)
    assert ack.packet_type == PacketType.REPLAY_DETECTED


def test_ack_generator_maps_bad_crc_flag():
    gen = AckGenerator(fog_node_id=1)
    ack = gen.generate(make_signed_packet(), AuthResult.AUTH_SUCCESS, crc_ok=False)
    assert ack.packet_type == PacketType.BAD_CRC


def test_ack_generator_maps_timeout_to_retry():
    gen = AckGenerator(fog_node_id=1)
    ack = gen.generate(make_signed_packet(), AuthResult.AUTH_TIMEOUT)
    assert ack.packet_type == PacketType.RETRY


def test_ack_is_a_well_formed_serializable_packet():
    gen = AckGenerator(fog_node_id=1)
    ack = gen.generate(make_signed_packet(), AuthResult.AUTH_FAIL)
    raw = ack.serialize()
    assert not ack.validate()
    assert len(raw) > 0


def test_generate_invalid_produces_invalid_packet_type():
    gen = AckGenerator(fog_node_id=1)
    ack = gen.generate_invalid(node_id=1)
    assert ack.packet_type == PacketType.INVALID_PACKET
