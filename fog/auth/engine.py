"""Authentication engine: runs each packet through an explicit state machine.

IDLE -> RECEIVED -> VALIDATING_INTEGRITY -> VALIDATING_TIMESTAMP ->
VALIDATING_NONCE -> VALIDATING_SEQUENCE -> VERIFYING_TAG -> SUCCESS | FAILED

Replay-cache-based duplicate detection (Phase B5) runs as a *separate*
pipeline stage after this engine reports success — see
:class:`fog.replay.protection.ReplayProtector` and
:mod:`fog.core.processor`. What this engine validates is packet-local
*format* correctness of the nonce/sequence/timestamp/tag, independent of
any cross-packet state.
"""

from __future__ import annotations

import time
from dataclasses import dataclass

from fog.auth.crypto import verify_tag
from fog.auth.keystore import KeyStore
from fog.config.schema import AuthConfig
from fog.protocol.enums import AuthResult, AuthState
from fog.protocol.packet import Packet


@dataclass(slots=True)
class AuthDecision:
    result: AuthResult
    state: AuthState
    reason: str = ""

    @property
    def ok(self) -> bool:
        return self.result == AuthResult.AUTH_SUCCESS


class AuthEngine:
    """Verifies packet integrity, freshness, and authenticity."""

    def __init__(self, config: AuthConfig, key_store: KeyStore) -> None:
        self._config = config
        self._keys = key_store

    # -- individual checks, exposed per Phase B4 spec ---------------------- #
    def verifyIntegrity(self, packet: Packet) -> bool:
        return packet.verifyCRC() and not packet.validate()

    def verifyTimestamp(self, packet: Packet, now: float | None = None) -> bool:
        now = time.time() if now is None else now
        return abs(now - packet.timestamp) <= self._config.max_timestamp_drift_s

    def verifyNonce(self, packet: Packet) -> bool:
        return len(packet.nonce) == 8 and packet.nonce != b"\x00" * 8

    def verifySequence(self, packet: Packet) -> bool:
        return packet.sequence_number >= 0

    def verifyTag(self, packet: Packet) -> bool:
        key = self._keys.get_key(packet.node_id)
        if key is None:
            return False
        return verify_tag(key, packet, self._config.hmac_digest_size)

    # -- state machine ------------------------------------------------------ #
    def authenticate(self, packet: Packet, now: float | None = None) -> AuthDecision:
        state = AuthState.RECEIVED

        state = AuthState.VALIDATING_INTEGRITY
        if not self.verifyIntegrity(packet):
            return AuthDecision(AuthResult.AUTH_BAD_PACKET, state, "CRC or structural validation failed")

        state = AuthState.VALIDATING_TIMESTAMP
        if not self.verifyTimestamp(packet, now):
            return AuthDecision(AuthResult.AUTH_TIMEOUT, state, "timestamp outside acceptable drift")

        state = AuthState.VALIDATING_NONCE
        if not self.verifyNonce(packet):
            return AuthDecision(AuthResult.AUTH_BAD_NONCE, state, "nonce missing or malformed")

        state = AuthState.VALIDATING_SEQUENCE
        if not self.verifySequence(packet):
            return AuthDecision(AuthResult.AUTH_BAD_SEQUENCE, state, "sequence number malformed")

        state = AuthState.VERIFYING_TAG
        if not self._keys.has_key(packet.node_id):
            return AuthDecision(AuthResult.AUTH_INVALID_KEY, state, f"no key for node {packet.node_id}")
        if not self.verifyTag(packet):
            return AuthDecision(AuthResult.AUTH_FAIL, state, "authentication tag mismatch")

        return AuthDecision(AuthResult.AUTH_SUCCESS, AuthState.SUCCESS)
