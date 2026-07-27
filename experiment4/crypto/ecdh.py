"""ECDH-P256 key agreement for Experiment 4's FULL mode.

Uses the ``cryptography`` package's audited SECP256R1 implementation
directly -- never reimplemented -- exactly matching this repo's existing
policy for experiment2's ``ECDHBenchmark`` (see pyproject.toml's
``experiment2`` extra comment). The wire format (SEC1 uncompressed point,
``0x04 || X(32) || Y(32)`` = 65 bytes) is the same one mbedTLS 3.x's opaque
``mbedtls_ecdh_context`` API (``mbedtls_ecdh_make_public``/``read_public``)
produces and consumes on the firmware side
(``firmware/experiment4_sender/experiment4_sender.ino``), so the two
interoperate without any repacking.

The raw ECDH output (the shared secret's X coordinate) is never used
directly as a key -- :func:`derive_session_key` always runs it through
HKDF-SHA256 first, the same construction
``puf_simulation.crypto.kdf.derive_key`` uses for the PUF-rooted key, so
both of Experiment 4's keyed modes derive keys the same way.
"""

from __future__ import annotations

import hashlib
import hmac
from dataclasses import dataclass

from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

_CURVE = ec.SECP256R1()
PUBLIC_KEY_BYTES = 65  # uncompressed point: 0x04 || X(32) || Y(32)
_HASH_LEN = hashlib.sha256().digest_size


@dataclass(slots=True)
class EphemeralKeyPair:
    """One side's ephemeral ECDH keypair for a single key-exchange round."""

    _private_key: ec.EllipticCurvePrivateKey
    public_bytes: bytes

    @classmethod
    def generate(cls) -> EphemeralKeyPair:
        private_key = ec.generate_private_key(_CURVE)
        public_bytes = private_key.public_key().public_bytes(
            encoding=Encoding.X962,
            format=PublicFormat.UncompressedPoint,
        )
        return cls(_private_key=private_key, public_bytes=public_bytes)

    def shared_secret(self, peer_public_bytes: bytes) -> bytes:
        """The raw ECDH shared secret (32-byte X coordinate) -- feed this
        through :func:`derive_session_key`, never use it as a key directly."""
        if len(peer_public_bytes) != PUBLIC_KEY_BYTES:
            raise ValueError(f"peer public key must be {PUBLIC_KEY_BYTES} bytes, got {len(peer_public_bytes)}")
        peer_key = ec.EllipticCurvePublicKey.from_encoded_point(_CURVE, peer_public_bytes)
        return self._private_key.exchange(ec.ECDH(), peer_key)


def _hkdf_extract(salt: bytes, ikm: bytes) -> bytes:
    if not salt:
        salt = bytes(_HASH_LEN)
    return hmac.new(salt, ikm, hashlib.sha256).digest()


def _hkdf_expand(prk: bytes, info: bytes, length: int) -> bytes:
    n = -(-length // _HASH_LEN)
    if n > 255:
        raise ValueError(f"requested key length {length} bytes exceeds HKDF-SHA256's 255*32 byte limit")
    t = b""
    okm = b""
    for i in range(1, n + 1):
        t = hmac.new(prk, t + info + bytes([i]), hashlib.sha256).digest()
        okm += t
    return okm[:length]


def derive_session_key(shared_secret: bytes, *, info: bytes = b"ehclap-exp4-ecdh-session", length: int = 16) -> bytes:
    """HKDF-SHA256(shared_secret) -> a ``length``-byte ASCON session key.

    Deterministic given the same shared secret + info, matching what the
    fog node and firmware must reproduce independently once each has
    computed the same ``shared_secret``.
    """
    prk = _hkdf_extract(b"", shared_secret)
    return _hkdf_expand(prk, info, length)
