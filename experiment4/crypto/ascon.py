"""ASCON-128 (``ascon128v12``) authenticated encryption -- pure Python port.

Byte-exact translation of the public-domain (CC0) reference implementation
at https://github.com/ascon/ascon-c, tag ``v1.2.6.1``, path
``crypto_aead/ascon128v12/ref`` -- the exact same upstream source
``firmware/experiment4_sender``'s ``ascon_ref.cpp`` is ported from (see that
file's header comment), so the fog node and the sender compute byte-identical
ciphertext/tag for the same key/nonce/AD/plaintext. Verified in
``experiment4/tests/test_ascon.py`` against real Count=1 and Count=401
vectors from that tag's own ``LWC_AEAD_KAT_128_128.txt`` -- not just a
roundtrip self-check.

Sizes (fixed by the algorithm, matching ``api.h``): 16-byte key, 16-byte
nonce, 16-byte tag. Rate is 8 bytes (one ``uint64``) per absorption/squeeze
step.
"""

from __future__ import annotations

_MASK64 = 0xFFFFFFFFFFFFFFFF
_RATE = 8  # ASCON_128_RATE, bytes
KEY_BYTES = 16
NONCE_BYTES = 16
TAG_BYTES = 16

_PA_ROUNDS = 12
_PB_ROUNDS = 6
_IV = ((KEY_BYTES * 8) << 56) | ((_RATE * 8) << 48) | (_PA_ROUNDS << 40) | (_PB_ROUNDS << 32)

_P12_CONSTANTS = (0xF0, 0xE1, 0xD2, 0xC3, 0xB4, 0xA5, 0x96, 0x87, 0x78, 0x69, 0x5A, 0x4B)
_P6_CONSTANTS = _P12_CONSTANTS[6:]


class AsconError(ValueError):
    """Raised on malformed inputs or (for decrypt) tag verification failure."""


def _ror(x: int, n: int) -> int:
    return ((x >> n) | (x << (64 - n))) & _MASK64


def _round(state: list[int], constant: int) -> None:
    state[2] ^= constant

    state[0] ^= state[4]
    state[4] ^= state[3]
    state[2] ^= state[1]

    t0 = state[0] ^ ((~state[1] & _MASK64) & state[2])
    t1 = state[1] ^ ((~state[2] & _MASK64) & state[3])
    t2 = state[2] ^ ((~state[3] & _MASK64) & state[4])
    t3 = state[3] ^ ((~state[4] & _MASK64) & state[0])
    t4 = state[4] ^ ((~state[0] & _MASK64) & state[1])

    t1 ^= t0
    t0 ^= t4
    t3 ^= t2
    t2 = ~t2 & _MASK64

    state[0] = (t0 ^ _ror(t0, 19) ^ _ror(t0, 28)) & _MASK64
    state[1] = (t1 ^ _ror(t1, 61) ^ _ror(t1, 39)) & _MASK64
    state[2] = (t2 ^ _ror(t2, 1) ^ _ror(t2, 6)) & _MASK64
    state[3] = (t3 ^ _ror(t3, 10) ^ _ror(t3, 17)) & _MASK64
    state[4] = (t4 ^ _ror(t4, 7) ^ _ror(t4, 41)) & _MASK64


def _permute(state: list[int], rounds: tuple[int, ...]) -> None:
    for constant in rounds:
        _round(state, constant)


def _load_bytes(data: bytes, n: int) -> int:
    """``LOADBYTES``: the first ``n`` bytes of ``data``, big-endian, as the
    top ``n`` bytes of a 64-bit word (remaining low bytes zero)."""
    if n == 0:
        return 0
    return int.from_bytes(data[:n], "big") << (8 * (8 - n))


def _store_bytes(word: int, n: int) -> bytes:
    """``STOREBYTES``: the top ``n`` bytes of ``word``, big-endian."""
    if n == 0:
        return b""
    return ((word >> (8 * (8 - n))) & ((1 << (8 * n)) - 1)).to_bytes(n, "big")


def _clear_bytes(word: int, n: int) -> int:
    """``CLEARBYTES``: zero the top ``n`` bytes of ``word``."""
    if n == 0:
        return word
    keep_bits = 8 * (8 - n)
    return word & ((1 << keep_bits) - 1) if keep_bits else 0


def _pad(i: int) -> int:
    return 0x80 << (8 * (8 - i - 1)) if i < 8 else 0


def _initialize(key: bytes, nonce: bytes) -> list[int]:
    k0 = int.from_bytes(key[0:8], "big")
    k1 = int.from_bytes(key[8:16], "big")
    n0 = int.from_bytes(nonce[0:8], "big")
    n1 = int.from_bytes(nonce[8:16], "big")

    state = [_IV, k0, k1, n0, n1]
    _permute(state, _P12_CONSTANTS[: _PA_ROUNDS])
    state[3] ^= k0
    state[4] ^= k1
    return state


def _absorb_ad(state: list[int], associated_data: bytes) -> None:
    if not associated_data:
        return
    ad = associated_data
    while len(ad) >= _RATE:
        state[0] ^= _load_bytes(ad, 8)
        _permute(state, _P6_CONSTANTS[:_PB_ROUNDS])
        ad = ad[_RATE:]
    state[0] ^= _load_bytes(ad, len(ad))
    state[0] ^= _pad(len(ad))
    _permute(state, _P6_CONSTANTS[:_PB_ROUNDS])


def _finalize(state: list[int], k0: int, k1: int) -> bytes:
    state[1] ^= k0
    state[2] ^= k1
    _permute(state, _P12_CONSTANTS[:_PA_ROUNDS])
    state[3] ^= k0
    state[4] ^= k1
    return _store_bytes(state[3], 8) + _store_bytes(state[4], 8)


def encrypt(key: bytes, nonce: bytes, plaintext: bytes, associated_data: bytes = b"") -> bytes:
    """Encrypt ``plaintext`` under ``key``/``nonce`` with ``associated_data``
    authenticated but not encrypted. Returns ``ciphertext || tag`` (``len(plaintext) + 16`` bytes).
    """
    if len(key) != KEY_BYTES:
        raise AsconError(f"key must be {KEY_BYTES} bytes, got {len(key)}")
    if len(nonce) != NONCE_BYTES:
        raise AsconError(f"nonce must be {NONCE_BYTES} bytes, got {len(nonce)}")

    k0 = int.from_bytes(key[0:8], "big")
    k1 = int.from_bytes(key[8:16], "big")

    state = _initialize(key, nonce)
    _absorb_ad(state, associated_data)
    state[4] ^= 1  # domain separation

    out = bytearray()
    m = plaintext
    while len(m) >= _RATE:
        block = _load_bytes(m, 8)
        state[0] ^= block
        out += _store_bytes(state[0], 8)
        _permute(state, _P6_CONSTANTS[:_PB_ROUNDS])
        m = m[_RATE:]
    state[0] ^= _load_bytes(m, len(m))
    out += _store_bytes(state[0], len(m))
    state[0] ^= _pad(len(m))

    tag = _finalize(state, k0, k1)
    return bytes(out) + tag


def decrypt(key: bytes, nonce: bytes, ciphertext_and_tag: bytes, associated_data: bytes = b"") -> bytes:
    """Verify and decrypt ``ciphertext || tag``. Raises :class:`AsconError`
    on tag mismatch (constant-time comparison, as the reference does)."""
    if len(key) != KEY_BYTES:
        raise AsconError(f"key must be {KEY_BYTES} bytes, got {len(key)}")
    if len(nonce) != NONCE_BYTES:
        raise AsconError(f"nonce must be {NONCE_BYTES} bytes, got {len(nonce)}")
    if len(ciphertext_and_tag) < TAG_BYTES:
        raise AsconError("ciphertext shorter than the tag length")

    ciphertext, tag = ciphertext_and_tag[:-TAG_BYTES], ciphertext_and_tag[-TAG_BYTES:]

    k0 = int.from_bytes(key[0:8], "big")
    k1 = int.from_bytes(key[8:16], "big")

    state = _initialize(key, nonce)
    _absorb_ad(state, associated_data)
    state[4] ^= 1

    out = bytearray()
    c = ciphertext
    while len(c) >= _RATE:
        c0 = _load_bytes(c, 8)
        out += _store_bytes(state[0] ^ c0, 8)
        state[0] = c0
        _permute(state, _P6_CONSTANTS[:_PB_ROUNDS])
        c = c[_RATE:]
    n = len(c)
    c0 = _load_bytes(c, n)
    out += _store_bytes(state[0] ^ c0, n)
    state[0] = _clear_bytes(state[0], n)
    state[0] |= c0
    state[0] ^= _pad(n)

    computed_tag = _finalize(state, k0, k1)

    import hmac as _hmac

    if not _hmac.compare_digest(computed_tag, tag):
        raise AsconError("ASCON tag verification failed")
    return bytes(out)
