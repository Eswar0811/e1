"""Tests for fog.testbed.packet_generator.TestbedPacketGenerator."""

from __future__ import annotations

import random

from fog.config.schema import PacketMixConfig
from fog.testbed.node import VirtualNode
from fog.testbed.packet_generator import TestbedPacketGenerator
from fog.testbed.packet_types import PacketKind

KEY = b"\x22" * 16


def test_choose_kind_respects_all_weight_on_one_kind():
    mix = PacketMixConfig(
        normal=0.0,
        corrupted=0.0,
        tampered=0.0,
        replay=0.0,
        delayed=0.0,
        duplicate=0.0,
        oversized=1.0,
        empty=0.0,
        random=0.0,
        malformed=0.0,
    )
    gen = TestbedPacketGenerator(mix, random.Random(1))
    for _ in range(20):
        assert gen.choose_kind() == PacketKind.OVERSIZED


def test_generate_forced_kind_overrides_mix():
    mix = PacketMixConfig(
        normal=1.0,
        corrupted=0.0,
        tampered=0.0,
        replay=0.0,
        delayed=0.0,
        duplicate=0.0,
        oversized=0.0,
        empty=0.0,
        random=0.0,
        malformed=0.0,
    )
    gen = TestbedPacketGenerator(mix, random.Random(2))
    node = VirtualNode(node_id=1, key=KEY)
    generated = gen.generate(node, kind=PacketKind.EMPTY)
    assert generated.kind == PacketKind.EMPTY


def test_generate_reproducible_with_same_seed_and_call_sequence():
    mix = PacketMixConfig()
    node1 = VirtualNode(node_id=5, key=KEY)
    node2 = VirtualNode(node_id=5, key=KEY)
    gen1 = TestbedPacketGenerator(mix, random.Random(777))
    gen2 = TestbedPacketGenerator(mix, random.Random(777))
    kinds1 = [gen1.generate(node1).kind for _ in range(30)]
    kinds2 = [gen2.generate(node2).kind for _ in range(30)]
    assert kinds1 == kinds2


def test_generate_covers_multiple_kinds_over_many_draws():
    mix = PacketMixConfig()  # default mix has non-zero weight on every kind
    gen = TestbedPacketGenerator(mix, random.Random(3))
    node = VirtualNode(node_id=1, key=KEY)
    seen = {gen.generate(node).kind for _ in range(500)}
    assert len(seen) >= 5  # should see a good spread, not just "normal"
