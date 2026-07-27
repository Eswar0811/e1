"""Phase D7 -- device key derivation.

``derive_key`` turns the reconstructed PUF secret into a fixed-length
device key via a configurable KDF (HKDF-SHA256, RFC 5869, or a plain
SHA-256 fallback). The secret itself is never logged or persisted by this
module; :class:`~puf_simulation.core.models.DeviceKey` deliberately omits
key material from its ``repr`` so it can't leak into logs by accident.
"""

from __future__ import annotations

import base64
import hashlib
import hmac

import numpy as np

from puf_simulation.config.schema import CryptoConfig, KDFAlgorithm
from puf_simulation.core.math_utils import bits_to_bytes
from puf_simulation.core.models import DeviceKey

_HASH_LEN = hashlib.sha256().digest_size


def _hkdf_extract(salt: bytes, ikm: bytes) -> bytes:
    if not salt:
        salt = bytes(_HASH_LEN)
    return hmac.new(salt, ikm, hashlib.sha256).digest()


def _hkdf_expand(prk: bytes, info: bytes, length: int) -> bytes:
    n = -(-length // _HASH_LEN)  # ceil division
    if n > 255:
        raise ValueError(f"requested key length {length} bytes exceeds HKDF-SHA256's 255*32 byte limit")
    t = b""
    okm = b""
    for i in range(1, n + 1):
        t = hmac.new(prk, t + info + bytes([i]), hashlib.sha256).digest()
        okm += t
    return okm[:length]


def derive_key(secret_bits: np.ndarray, config: CryptoConfig, *, salt: bytes = b"") -> DeviceKey:
    """Derive a ``config.key_length_bits``-bit :class:`DeviceKey` from the
    reconstructed PUF secret. Deterministic: the same secret + config always
    yields the same key, matching what firmware must reproduce independently.
    """
    ikm = bits_to_bytes(secret_bits)
    length_bytes = config.key_length_bits // 8

    if config.algorithm == KDFAlgorithm.HKDF_SHA256:
        prk = _hkdf_extract(salt, ikm)
        key_bytes = _hkdf_expand(prk, config.hkdf_info.encode("utf-8"), length_bytes)
    elif config.algorithm == KDFAlgorithm.SHA256:
        key_bytes = hashlib.sha256(salt + ikm + config.hkdf_info.encode("utf-8")).digest()[:length_bytes]
    else:
        raise ValueError(f"unknown KDF algorithm: {config.algorithm}")

    return DeviceKey(key_bytes=key_bytes, length_bits=config.key_length_bits, algorithm=config.algorithm.value)


def verify_key(reference_key: DeviceKey, candidate_key: DeviceKey) -> bool:
    """Constant-time comparison -- never use ``==`` on key material directly."""
    return reference_key.length_bits == candidate_key.length_bits and hmac.compare_digest(
        reference_key.key_bytes, candidate_key.key_bytes
    )


def export_key(key: DeviceKey, fmt: str = "hex") -> str:
    """Explicit, opt-in export of key material as text. Callers are
    responsible for handling the result as a secret (this function
    deliberately does not log or write it anywhere itself).
    """
    if fmt == "hex":
        return key.key_bytes.hex()
    if fmt == "base64":
        return base64.b64encode(key.key_bytes).decode("ascii")
    raise ValueError(f"unknown export format: {fmt!r} (use 'hex' or 'base64')")
