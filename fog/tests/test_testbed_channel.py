"""Tests for fog.testbed.channel.ChannelModel."""

from __future__ import annotations

import random

from fog.config.schema import ChannelModelConfig
from fog.testbed.channel import ChannelModel
from fog.testbed.packet_types import GeneratedPacket, PacketKind


def _frame(delay_hint_ms: float = 0.0, parseable: bool = True) -> GeneratedPacket:
    return GeneratedPacket(
        raw=b"\x01\x02\x03\x04",
        kind=PacketKind.NORMAL,
        node_id=1,
        ground_truth_attack=None,
        delay_hint_ms=delay_hint_ms,
        parseable=parseable,
    )


def test_certain_loss_drops_everything():
    cfg = ChannelModelConfig(loss_probability=1.0)
    channel = ChannelModel(cfg, random.Random(1))
    deliveries = channel.transmit(_frame())
    assert len(deliveries) == 1
    assert deliveries[0].outcome.delivered is False
    assert deliveries[0].outcome.drop_reason == "channel_loss"


def test_zero_loss_and_zero_duplicate_delivers_exactly_once():
    cfg = ChannelModelConfig(loss_probability=0.0, duplicate_probability=0.0, corruption_probability=0.0)
    channel = ChannelModel(cfg, random.Random(1))
    for _ in range(50):
        deliveries = channel.transmit(_frame())
        assert len(deliveries) == 1
        assert deliveries[0].outcome.delivered is True
        assert deliveries[0].outcome.duplicate is False


def test_certain_duplicate_produces_two_deliveries():
    cfg = ChannelModelConfig(loss_probability=0.0, duplicate_probability=1.0)
    channel = ChannelModel(cfg, random.Random(1))
    deliveries = channel.transmit(_frame())
    assert len(deliveries) == 2
    assert deliveries[0].outcome.duplicate is False
    assert deliveries[1].outcome.duplicate is True
    assert deliveries[1].arrival_offset_s >= deliveries[0].arrival_offset_s
    assert deliveries[0].raw == deliveries[1].raw


def test_certain_corruption_flips_a_byte():
    cfg = ChannelModelConfig(loss_probability=0.0, duplicate_probability=0.0, corruption_probability=1.0)
    channel = ChannelModel(cfg, random.Random(1))
    original = _frame()
    deliveries = channel.transmit(original)
    assert deliveries[0].outcome.corrupted is True
    assert deliveries[0].raw != original.raw


def test_non_parseable_frames_are_never_marked_corrupted():
    cfg = ChannelModelConfig(loss_probability=0.0, corruption_probability=1.0)
    channel = ChannelModel(cfg, random.Random(1))
    deliveries = channel.transmit(_frame(parseable=False))
    assert deliveries[0].outcome.corrupted is False


def test_delay_hint_increases_arrival_offset():
    cfg = ChannelModelConfig(loss_probability=0.0, delay_ms_min=0.0, delay_ms_max=0.0, jitter_ms=0.0)
    channel = ChannelModel(cfg, random.Random(1))
    no_delay = channel.transmit(_frame(delay_hint_ms=0.0))[0]
    with_delay = channel.transmit(_frame(delay_hint_ms=2000.0))[0]
    assert with_delay.arrival_offset_s > no_delay.arrival_offset_s
    assert with_delay.arrival_offset_s == 2.0


def test_arrival_offset_never_negative():
    cfg = ChannelModelConfig(
        loss_probability=0.0, delay_ms_min=0.0, delay_ms_max=1.0, jitter_ms=50.0, out_of_order_probability=1.0
    )
    channel = ChannelModel(cfg, random.Random(4))
    for _ in range(50):
        deliveries = channel.transmit(_frame())
        assert deliveries[0].arrival_offset_s >= 0.0
