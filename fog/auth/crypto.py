"""Low-level tag computation, shared by the auth engine and the simulator.

Kept dependency-free (no imports from :mod:`fog.io` or :mod:`fog.simulator`)
so that both the verifier (auth engine) and the producer (simulated nodes,
and eventually real firmware) compute tags identically.
"""

from __future__ import annotations

import hashlib
import hmac

from fog.protocol.packet import Packet


def compute_tag(key: bytes, packet: Packet, digest_size: int = 16) -> bytes:
    """Compute an HMAC-SHA256 tag over ``packet.signing_bytes()``, truncated."""
    digest = hmac.new(key, packet.signing_bytes(), hashlib.sha256).digest()
    return digest[:digest_size]


def verify_tag(key: bytes, packet: Packet, digest_size: int = 16) -> bool:
    expected = compute_tag(key, packet, digest_size)
    actual = packet.auth_tag[:digest_size]
    return hmac.compare_digest(expected, actual)
