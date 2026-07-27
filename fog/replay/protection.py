"""Replay protection: combines sliding window, nonce cache, and sequence cache
into a single check invoked by the packet processor after authentication.
"""

from __future__ import annotations

import time
from dataclasses import dataclass

from fog.config.schema import ReplayProtectionConfig
from fog.protocol.enums import AuthResult
from fog.protocol.packet import Packet
from fog.replay.nonce_cache import NonceCache
from fog.replay.sequence_cache import SequenceCache
from fog.replay.sliding_window import PerNodeSlidingWindow


@dataclass(slots=True)
class ReplayCheckResult:
    result: AuthResult
    reason: str = ""

    @property
    def ok(self) -> bool:
        return self.result == AuthResult.AUTH_SUCCESS


class ReplayProtector:
    """Stateful replay-attack defense, one instance per running fog node."""

    def __init__(self, config: ReplayProtectionConfig) -> None:
        self._config = config
        self._window = PerNodeSlidingWindow(config.sliding_window_size)
        self._nonces = NonceCache(config.nonce_cache_size, config.nonce_cache_ttl_s)
        self._sequences = SequenceCache(config.sequence_cache_size)
        self._last_sweep = time.time()

    def check(self, packet: Packet, now: float | None = None) -> ReplayCheckResult:
        now = time.time() if now is None else now
        self._maybe_sweep(now)

        if abs(now - packet.timestamp) > self._config.max_timestamp_drift_s:
            return ReplayCheckResult(
                AuthResult.AUTH_TIMEOUT,
                f"timestamp drift {abs(now - packet.timestamp):.1f}s exceeds " f"{self._config.max_timestamp_drift_s}s",
            )

        if self._sequences.is_duplicate(packet.node_id, packet.sequence_number):
            return ReplayCheckResult(AuthResult.AUTH_REPLAY, "duplicate sequence number")

        if not self._window.check_and_update(packet.node_id, packet.sequence_number):
            return ReplayCheckResult(AuthResult.AUTH_REPLAY, "sequence outside sliding window")

        if self._nonces.seen(packet.node_id, packet.nonce, now):
            return ReplayCheckResult(AuthResult.AUTH_REPLAY, "duplicate nonce")

        return ReplayCheckResult(AuthResult.AUTH_SUCCESS)

    def _maybe_sweep(self, now: float) -> None:
        if now - self._last_sweep >= self._config.expire_sweep_interval_s:
            self._nonces.expire(now)
            self._last_sweep = now

    def reset(self, node_id: int | None = None) -> None:
        self._window.reset(node_id)

    @property
    def stats(self) -> dict[str, int]:
        return {
            "nonce_cache_size": len(self._nonces),
            "sequence_cache_size": len(self._sequences),
        }
