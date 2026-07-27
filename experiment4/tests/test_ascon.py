"""Validates experiment4.crypto.ascon against real vectors from the same
upstream tag (ascon-c v1.2.6.1, ascon128v12) firmware/experiment4_sender's
ascon_ref.cpp is ported from -- not just a self-consistency roundtrip.
"""

from __future__ import annotations

import pytest

from experiment4.crypto import ascon

_KEY = bytes.fromhex("000102030405060708090A0B0C0D0E0F")
_NONCE = bytes.fromhex("000102030405060708090A0B0C0D0E0F")


def test_kat_count_1_empty_pt_empty_ad():
    ct = ascon.encrypt(_KEY, _NONCE, b"", b"")
    assert ct == bytes.fromhex("E355159F292911F794CB1432A0103A8A")


def test_kat_count_401_pt12_ad4():
    pt = bytes.fromhex("000102030405060708090A0B")
    ad = bytes.fromhex("00010203")
    ct = ascon.encrypt(_KEY, _NONCE, pt, ad)
    assert ct == bytes.fromhex("7763F8BA6CE91ED1684F018AAAAE6426B668C95B845B822166A11D59")


def test_kat_count_3_empty_pt_ad2bytes():
    ct = ascon.encrypt(_KEY, _NONCE, b"", bytes.fromhex("0001"))
    assert ct == bytes.fromhex("CE1936FBDD191058DEA8769B79319858")


def test_roundtrip():
    pt = b"exp4-telemetry-block-12b"
    ad = b"header-associated-data"
    ct = ascon.encrypt(_KEY, _NONCE, pt, ad)
    assert ascon.decrypt(_KEY, _NONCE, ct, ad) == pt


def test_tampered_ciphertext_rejected():
    pt = b"12-byte-tele"
    ct = bytearray(ascon.encrypt(_KEY, _NONCE, pt, b""))
    ct[0] ^= 0xFF
    with pytest.raises(ascon.AsconError):
        ascon.decrypt(_KEY, _NONCE, bytes(ct), b"")


def test_tampered_tag_rejected():
    pt = b"12-byte-tele"
    ct = bytearray(ascon.encrypt(_KEY, _NONCE, pt, b""))
    ct[-1] ^= 0xFF
    with pytest.raises(ascon.AsconError):
        ascon.decrypt(_KEY, _NONCE, bytes(ct), b"")


def test_wrong_ad_rejected():
    pt = b"12-byte-tele"
    ct = ascon.encrypt(_KEY, _NONCE, pt, b"correct-ad")
    with pytest.raises(ascon.AsconError):
        ascon.decrypt(_KEY, _NONCE, ct, b"wrong-ad!!")


def test_wrong_key_length_rejected():
    with pytest.raises(ascon.AsconError):
        ascon.encrypt(b"short", _NONCE, b"", b"")


def test_wrong_nonce_length_rejected():
    with pytest.raises(ascon.AsconError):
        ascon.encrypt(_KEY, b"short", b"", b"")
