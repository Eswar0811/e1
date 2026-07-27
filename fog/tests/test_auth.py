from __future__ import annotations

import time

from fog.auth.engine import AuthEngine
from fog.auth.keystore import KeyStore, SimulatedKeyProvider
from fog.protocol.enums import AuthResult
from fog.tests.conftest import NODE_ID, TEST_KEY, make_signed_packet


def test_authenticate_success(auth_config, key_store):
    engine = AuthEngine(auth_config, key_store)
    decision = engine.authenticate(make_signed_packet())
    assert decision.ok
    assert decision.result == AuthResult.AUTH_SUCCESS


def test_authenticate_bad_tag(auth_config, key_store):
    engine = AuthEngine(auth_config, key_store)
    packet = make_signed_packet()
    packet.auth_tag = bytes(16)  # wrong tag
    packet.serialize()
    decision = engine.authenticate(packet)
    assert decision.result == AuthResult.AUTH_FAIL


def test_authenticate_unknown_node_is_invalid_key(auth_config, key_store):
    engine = AuthEngine(auth_config, key_store)
    packet = make_signed_packet(node_id=999)
    decision = engine.authenticate(packet)
    assert decision.result == AuthResult.AUTH_INVALID_KEY


def test_authenticate_stale_timestamp_times_out(auth_config, key_store):
    engine = AuthEngine(auth_config, key_store)
    packet = make_signed_packet(timestamp=int(time.time()) - 10_000)
    decision = engine.authenticate(packet)
    assert decision.result == AuthResult.AUTH_TIMEOUT


def test_authenticate_zero_nonce_is_bad_nonce(auth_config, key_store):
    from fog.auth.crypto import compute_tag

    engine = AuthEngine(auth_config, key_store)
    packet = make_signed_packet()
    packet.nonce = b"\x00" * 8
    packet.auth_tag = compute_tag(TEST_KEY, packet, 16)
    packet.serialize()
    decision = engine.authenticate(packet)
    assert decision.result == AuthResult.AUTH_BAD_NONCE


def test_authenticate_bad_crc_is_bad_packet(auth_config, key_store):
    engine = AuthEngine(auth_config, key_store)
    packet = make_signed_packet()
    packet.serialize()
    packet.crc ^= 0xFFFF  # desync stored CRC from the computed one
    decision = engine.authenticate(packet)
    assert decision.result == AuthResult.AUTH_BAD_PACKET


def test_simulated_key_provider_hex_roundtrip():
    provider = SimulatedKeyProvider({1: TEST_KEY.hex()})
    assert provider.has_key(1)
    assert provider.get_key(1) == TEST_KEY
    assert not provider.has_key(2)


def test_keystore_facade_delegates():
    store = KeyStore(SimulatedKeyProvider({NODE_ID: TEST_KEY.hex()}))
    assert store.get_key(NODE_ID) == TEST_KEY
    assert store.get_key(9999) is None
