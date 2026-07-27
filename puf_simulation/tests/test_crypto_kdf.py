from __future__ import annotations

import numpy as np
import pytest

from puf_simulation.config.schema import CryptoConfig
from puf_simulation.crypto.kdf import derive_key, export_key, verify_key


@pytest.fixture
def secret():
    return np.random.default_rng(0).integers(0, 2, 128, dtype=np.uint8)


def test_derive_key_is_deterministic(secret):
    cfg = CryptoConfig()
    assert verify_key(derive_key(secret, cfg), derive_key(secret, cfg))


def test_derive_key_differs_for_different_secrets(secret):
    cfg = CryptoConfig()
    other = secret.copy()
    other[0] ^= 1
    assert not verify_key(derive_key(secret, cfg), derive_key(other, cfg))


@pytest.mark.parametrize("bits", [128, 192, 256])
def test_derive_key_respects_configured_length(secret, bits):
    key = derive_key(secret, CryptoConfig(key_length_bits=bits))
    assert key.length_bits == bits
    assert len(key.key_bytes) == bits // 8


def test_sha256_algorithm_also_works(secret):
    key = derive_key(secret, CryptoConfig(algorithm="sha256", key_length_bits=256))
    assert len(key.key_bytes) == 32


def test_different_hkdf_info_changes_key(secret):
    key_a = derive_key(secret, CryptoConfig(hkdf_info="context-a"))
    key_b = derive_key(secret, CryptoConfig(hkdf_info="context-b"))
    assert not verify_key(key_a, key_b)


def test_export_key_formats(secret):
    key = derive_key(secret, CryptoConfig(key_length_bits=128))
    assert len(export_key(key, "hex")) == 32
    assert bytes.fromhex(export_key(key, "hex")) == key.key_bytes
    import base64

    assert base64.b64decode(export_key(key, "base64")) == key.key_bytes
    with pytest.raises(ValueError):
        export_key(key, "not-a-format")


def test_device_key_repr_never_leaks_key_bytes(secret):
    key = derive_key(secret, CryptoConfig())
    assert key.key_bytes.hex() not in repr(key)
    assert key.fingerprint() in repr(key)
