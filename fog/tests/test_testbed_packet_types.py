"""Tests for the ten packet-generation strategies in fog.testbed.packet_types."""

from __future__ import annotations

import random

import pytest

from fog.protocol.packet import Packet, PacketDecodeError
from fog.testbed.node import VirtualNode
from fog.testbed.packet_types import (
    GenerationContext,
    PacketKind,
    build_strategy_registry,
)

KEY = b"\x11" * 16


def _ctx(node: VirtualNode | None = None, seed: int = 1, **overrides) -> GenerationContext:
    defaults = dict(
        node=node or VirtualNode(node_id=1, key=KEY),
        rng=random.Random(seed),
        hmac_digest_size=16,
        payload_size_min=8,
        payload_size_max=32,
    )
    defaults.update(overrides)
    return GenerationContext(**defaults)


def test_registry_has_all_ten_kinds():
    registry = build_strategy_registry()
    assert set(registry.keys()) == set(PacketKind)


def test_normal_packet_is_valid_and_verifiable():
    registry = build_strategy_registry()
    ctx = _ctx()
    generated = registry[PacketKind.NORMAL].build(ctx)
    packet = Packet.deserialize(generated.raw)
    assert packet.verifyCRC()
    assert generated.ground_truth_attack is None
    assert generated.node_id == 1
    assert ctx.node.history == [generated.raw]


def test_normal_packet_records_nonce_reuse_and_bad_key_ground_truth():
    registry = build_strategy_registry()
    node = VirtualNode(node_id=1, key=KEY)
    ctx = _ctx(node=node, force_wrong_key=True)
    generated = registry[PacketKind.NORMAL].build(ctx)
    assert generated.ground_truth_attack == "bad_key"

    node2 = VirtualNode(node_id=2, key=KEY)
    ctx2 = _ctx(node=node2, force_nonce_reuse=True)
    first = registry[PacketKind.NORMAL].build(ctx2)
    assert first.ground_truth_attack == "nonce_reuse"  # no prior nonce yet -> still marked, no reuse actually happened
    second = registry[PacketKind.NORMAL].build(ctx2)
    assert second.ground_truth_attack == "nonce_reuse"
    p1 = Packet.deserialize(first.raw)
    p2 = Packet.deserialize(second.raw)
    assert p1.nonce == p2.nonce  # the reuse actually took effect on the second call
    assert p1.sequence_number != p2.sequence_number


def test_corrupted_packet_fails_crc():
    registry = build_strategy_registry()
    generated = registry[PacketKind.CORRUPTED].build(_ctx())
    packet = Packet.deserialize(generated.raw)
    assert not packet.verifyCRC()
    assert generated.ground_truth_attack == "corrupted"


def test_tampered_packet_has_valid_crc_but_wrong_tag():
    from fog.auth.crypto import verify_tag

    registry = build_strategy_registry()
    node = VirtualNode(node_id=1, key=KEY)
    generated = registry[PacketKind.TAMPERED].build(_ctx(node=node))
    packet = Packet.deserialize(generated.raw)
    assert packet.verifyCRC()  # recomputed after mutation, self-consistent
    assert not verify_tag(KEY, packet, 16)  # but the HMAC no longer matches
    assert generated.ground_truth_attack == "tampered"


def test_replay_falls_back_to_normal_when_no_history():
    registry = build_strategy_registry()
    node = VirtualNode(node_id=1, key=KEY)
    generated = registry[PacketKind.REPLAY].build(_ctx(node=node))
    assert generated.kind == PacketKind.NORMAL  # no history yet -> falls back
    assert generated.ground_truth_attack is None


def test_replay_reuses_prior_frame_once_history_exists():
    registry = build_strategy_registry()
    node = VirtualNode(node_id=1, key=KEY)
    normal = registry[PacketKind.NORMAL].build(_ctx(node=node))
    replay = registry[PacketKind.REPLAY].build(_ctx(node=node))
    assert replay.raw == normal.raw
    assert replay.kind == PacketKind.REPLAY
    assert replay.ground_truth_attack == "replay"


def test_duplicate_falls_back_to_normal_when_no_history():
    registry = build_strategy_registry()
    node = VirtualNode(node_id=1, key=KEY)
    generated = registry[PacketKind.DUPLICATE].build(_ctx(node=node))
    assert generated.kind == PacketKind.NORMAL


def test_duplicate_reuses_last_frame_verbatim():
    registry = build_strategy_registry()
    node = VirtualNode(node_id=1, key=KEY)
    normal = registry[PacketKind.NORMAL].build(_ctx(node=node))
    dup = registry[PacketKind.DUPLICATE].build(_ctx(node=node))
    assert dup.raw == normal.raw
    assert dup.ground_truth_attack is None


def test_delayed_packet_is_backdated_and_still_verifiable():
    registry = build_strategy_registry()
    node = VirtualNode(node_id=1, key=KEY)
    generated = registry[PacketKind.DELAYED].build(_ctx(node=node))
    packet = Packet.deserialize(generated.raw)
    assert packet.verifyCRC()
    assert generated.delay_hint_ms > 0
    assert generated.ground_truth_attack is None


def test_oversized_packet_payload_much_larger_than_normal():
    registry = build_strategy_registry()
    generated = registry[PacketKind.OVERSIZED].build(_ctx(payload_size_max=32))
    packet = Packet.deserialize(generated.raw)
    assert len(packet.payload) > 32 * 10


def test_empty_packet_has_zero_length_payload():
    registry = build_strategy_registry()
    generated = registry[PacketKind.EMPTY].build(_ctx())
    packet = Packet.deserialize(generated.raw)
    assert packet.payload == b""
    assert packet.verifyCRC()


def test_random_packet_is_not_parseable_as_protocol():
    registry = build_strategy_registry()
    generated = registry[PacketKind.RANDOM].build(_ctx())
    assert generated.parseable is False
    assert generated.ground_truth_attack == "random"
    # Random bytes either fail structural decoding outright, or (rarely, if
    # they happen to be long enough) decode but fail the CRC check -- either
    # way they must never look like a valid packet.
    try:
        packet = Packet.deserialize(generated.raw)
    except PacketDecodeError:
        pass
    else:
        assert not packet.verifyCRC()


def test_malformed_packet_is_truncated_below_minimum():
    registry = build_strategy_registry()
    generated = registry[PacketKind.MALFORMED].build(_ctx())
    assert generated.parseable is False
    assert generated.ground_truth_attack == "malformed"
    with pytest.raises(PacketDecodeError):
        Packet.deserialize(generated.raw)


def test_reproducible_given_same_seed():
    registry = build_strategy_registry()
    node_a = VirtualNode(node_id=1, key=KEY)
    node_b = VirtualNode(node_id=1, key=KEY)
    out_a = registry[PacketKind.NORMAL].build(_ctx(node=node_a, seed=99))
    out_b = registry[PacketKind.NORMAL].build(_ctx(node=node_b, seed=99))
    # Same seed, same key/node state -> only timestamp (real clock) can differ structurally;
    # sequence/nonce/payload-length selection must match exactly.
    pa, pb = Packet.deserialize(out_a.raw), Packet.deserialize(out_b.raw)
    assert pa.sequence_number == pb.sequence_number
    assert pa.nonce == pb.nonce
    assert len(pa.payload) == len(pb.payload)
