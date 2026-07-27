"""CRC-16/CCITT-FALSE implementation used to protect packet integrity on the wire."""

from __future__ import annotations

_POLY = 0x1021
_INIT = 0xFFFF


def crc16_ccitt(data: bytes, initial: int = _INIT) -> int:
    """Compute CRC-16/CCITT-FALSE over ``data``."""
    crc = initial
    for byte in data:
        crc ^= byte << 8
        for _ in range(8):
            if crc & 0x8000:
                crc = ((crc << 1) ^ _POLY) & 0xFFFF
            else:
                crc = (crc << 1) & 0xFFFF
    return crc & 0xFFFF
