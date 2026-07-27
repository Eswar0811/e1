from __future__ import annotations

import pytest

from experiment4.crypto import ecdh


def test_public_key_shape():
    kp = ecdh.EphemeralKeyPair.generate()
    assert len(kp.public_bytes) == ecdh.PUBLIC_KEY_BYTES
    assert kp.public_bytes[0] == 0x04  # SEC1 uncompressed point marker


def test_shared_secret_agrees_both_directions():
    alice = ecdh.EphemeralKeyPair.generate()
    bob = ecdh.EphemeralKeyPair.generate()
    assert alice.shared_secret(bob.public_bytes) == bob.shared_secret(alice.public_bytes)


def test_session_key_deterministic_and_correct_length():
    alice = ecdh.EphemeralKeyPair.generate()
    bob = ecdh.EphemeralKeyPair.generate()
    secret = alice.shared_secret(bob.public_bytes)
    key1 = ecdh.derive_session_key(secret)
    key2 = ecdh.derive_session_key(secret)
    assert key1 == key2
    assert len(key1) == 16


def test_different_peers_yield_different_session_keys():
    alice = ecdh.EphemeralKeyPair.generate()
    bob = ecdh.EphemeralKeyPair.generate()
    carol = ecdh.EphemeralKeyPair.generate()
    key_ab = ecdh.derive_session_key(alice.shared_secret(bob.public_bytes))
    key_ac = ecdh.derive_session_key(alice.shared_secret(carol.public_bytes))
    assert key_ab != key_ac


def test_rejects_wrong_length_peer_key():
    alice = ecdh.EphemeralKeyPair.generate()
    with pytest.raises(ValueError):
        alice.shared_secret(b"too-short")
