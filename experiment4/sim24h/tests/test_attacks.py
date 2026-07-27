from __future__ import annotations

import random

from experiment4.sim24h.attacks import AttackType, apply_forgery, draw_attack_type
from fog.protocol.enums import AuthLevel
from fog.protocol.packet import Packet, PacketType

_WEIGHTS = {"normal": 0.85, "forgery": 0.05, "replay": 0.05, "tampering": 0.05}


def test_draw_attack_type_is_deterministic_for_a_given_seed():
    seq_a = [draw_attack_type(random.Random(42), _WEIGHTS) for _ in range(200)]
    seq_b = [draw_attack_type(random.Random(42), _WEIGHTS) for _ in range(200)]
    assert seq_a == seq_b


def test_draw_attack_type_respects_weight_distribution_at_scale():
    rng = random.Random(7)
    counts = {t: 0 for t in AttackType}
    n = 20_000
    for _ in range(n):
        counts[draw_attack_type(rng, _WEIGHTS)] += 1
    assert abs(counts[AttackType.NORMAL] / n - 0.85) < 0.02
    assert abs(counts[AttackType.FORGERY] / n - 0.05) < 0.02


def _packet(auth_tag: bytes, payload: bytes = b"\x01\x02\x03\x04") -> Packet:
    return Packet(
        node_id=1,
        packet_type=PacketType.DATA,
        auth_level=AuthLevel.PUF_ASCON,
        timestamp=0,
        sequence_number=0,
        nonce=b"\x00" * 8,
        payload=payload,
        auth_tag=auth_tag,
    )


def test_apply_forgery_flips_a_bit_in_a_real_auth_tag():
    original_tag = b"\x01" * 16
    packet = _packet(auth_tag=original_tag)
    apply_forgery(packet, random.Random(1))
    assert packet.auth_tag != original_tag
    assert packet.payload == b"\x01\x02\x03\x04"  # untouched: tag was the corruption channel


def test_apply_forgery_falls_back_to_payload_when_tag_is_all_zero():
    # LIGHT-mode packets carry no tag (all-zero) -- forgery has to corrupt
    # the payload instead, since there is nothing else to attack.
    packet = _packet(auth_tag=b"\x00" * 16)
    original_payload = packet.payload
    apply_forgery(packet, random.Random(1))
    assert packet.auth_tag == b"\x00" * 16
    assert packet.payload != original_payload
