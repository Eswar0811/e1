from __future__ import annotations

import pytest

from experiment4 import protocol
from fog.protocol.enums import AuthLevel


def test_mode_auth_level_roundtrip():
    for mode in protocol.AuthMode:
        assert protocol.AuthMode.from_auth_level(mode.auth_level) is mode


def test_auth_level_values_are_additive_not_colliding():
    exp4_levels = {m.auth_level for m in protocol.AuthMode}
    original_levels = {AuthLevel.NONE, AuthLevel.HMAC_SHA256, AuthLevel.AES_GCM}
    assert exp4_levels.isdisjoint(original_levels)


def test_unrecognized_auth_level_raises():
    with pytest.raises(ValueError):
        protocol.AuthMode.from_auth_level(AuthLevel.HMAC_SHA256)


def test_telemetry_pack_unpack_roundtrip():
    packed = protocol.pack_telemetry(4.12, 0.045, 0.185)
    voltage, current, power = protocol.unpack_telemetry(packed)
    assert voltage == pytest.approx(4.12, abs=1e-4)
    assert current == pytest.approx(0.045, abs=1e-4)
    assert power == pytest.approx(0.185, abs=1e-4)
    assert len(packed) == protocol.TELEMETRY_LEN == 12


def test_ascon_nonce_is_16_bytes_and_deterministic():
    n1 = protocol.ascon_nonce(b"\x01" * 8, node_id=7, sequence_number=42)
    n2 = protocol.ascon_nonce(b"\x01" * 8, node_id=7, sequence_number=42)
    assert len(n1) == 16
    assert n1 == n2


def test_ascon_nonce_varies_with_sequence_and_node():
    base = protocol.ascon_nonce(b"\x01" * 8, node_id=7, sequence_number=1)
    other_seq = protocol.ascon_nonce(b"\x01" * 8, node_id=7, sequence_number=2)
    other_node = protocol.ascon_nonce(b"\x01" * 8, node_id=8, sequence_number=1)
    assert base != other_seq
    assert base != other_node


def test_ascon_nonce_rejects_wrong_length_packet_nonce():
    with pytest.raises(ValueError):
        protocol.ascon_nonce(b"\x01" * 7, node_id=1, sequence_number=1)
