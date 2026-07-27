from __future__ import annotations

from experiment4.config import ChannelConfig
from experiment4.gateway import Gateway
from fog.protocol.enums import AuthLevel, PacketType
from fog.protocol.packet import Packet


def _sample_packet() -> Packet:
    return Packet(
        node_id=1,
        packet_type=PacketType.DATA,
        auth_level=AuthLevel.LIGHTWEIGHT,
        timestamp=1000,
        sequence_number=0,
        nonce=b"\x01" * 8,
        payload=b"\x00" * 12,
    )


def test_forward_attaches_rssi_snr_within_configured_range():
    channel = ChannelConfig(rssi_min=-100.0, rssi_max=-60.0, snr_min=0.0, snr_max=10.0, packet_loss_probability=0.0)
    gateway = Gateway(channel, seed=1)
    raw = _sample_packet().serialize()

    result = gateway.forward(raw)

    assert not result.dropped
    assert result.packet is not None
    assert -100.0 <= result.packet.rssi <= -60.0
    assert 0.0 <= result.packet.snr <= 10.0


def test_forward_preserves_payload_and_mode():
    channel = ChannelConfig(packet_loss_probability=0.0)
    gateway = Gateway(channel, seed=2)
    original = _sample_packet()
    raw = original.serialize()

    result = gateway.forward(raw)

    assert result.packet is not None
    assert result.packet.payload == original.payload
    assert result.packet.auth_level == original.auth_level
    assert result.packet.node_id == original.node_id


def test_forward_recomputes_crc_so_it_stays_valid_after_rssi_snr_update():
    gateway = Gateway(ChannelConfig(packet_loss_probability=0.0), seed=3)
    raw = _sample_packet().serialize()

    result = gateway.forward(raw)

    assert result.packet is not None
    assert result.packet.verifyCRC()


def test_full_packet_loss_probability_drops_everything():
    gateway = Gateway(ChannelConfig(packet_loss_probability=1.0), seed=4)
    result = gateway.forward(_sample_packet().serialize())
    assert result.dropped
    assert result.packet is None


def test_undecodable_frame_reported_as_dropped():
    gateway = Gateway(ChannelConfig(packet_loss_probability=0.0), seed=5)
    result = gateway.forward(b"not a valid packet")
    assert result.dropped
    assert result.packet is None
