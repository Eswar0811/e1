"""Phase H8 -- replay detection at the RF-authentication fusion layer.

``fog.replay.protection.ReplayProtector`` already guards the protocol layer
(timestamp drift, duplicate sequence numbers, sliding window, duplicate
nonces) *inside* ``fog.core.processor.PacketProcessor``, upstream of
everything in this package -- see ``receiver/live_receiver.py``, which wires
a stock, unmodified ``PacketProcessor`` via ``fog.core.bootstrap.build_stack``.

This module is a deliberately independent, coarser second check, scoped
exactly to what Phase H8 asks for: reject duplicate packet IDs and repeated
timestamps, with a configurable timeout. It is not a reimplementation of
``fog.replay`` (no nonce/sequence-number bitmap logic here) -- it exists so
the fusion layer has its own defense-in-depth against a captured-and-replayed
packet, independent of whatever protocol-level replay cache is (or isn't)
wired in front of it.
"""

from __future__ import annotations

import time
from dataclasses import dataclass

from authentication.config import ReplayDetectorConfig
from fog.protocol.packet import Packet


@dataclass(slots=True)
class ReplayCheckOutcome:
    is_replay: bool
    reason: str = ""

    @property
    def ok(self) -> bool:
        return not self.is_replay


class ReplayDetector:
    """Tracks ``(node_id, timestamp, sequence_number)`` packet identities and
    ``(node_id, timestamp)`` timestamp reuse, each with a configurable TTL."""

    def __init__(self, config: ReplayDetectorConfig | None = None) -> None:
        config = config or ReplayDetectorConfig()
        self._timeout_s = config.timeout_s
        self._max_entries = config.max_entries
        self._seen_ids: dict[tuple[int, int, int], float] = {}
        self._seen_timestamps: dict[tuple[int, int], int] = {}

    def _expire(self, now: float) -> None:
        cutoff = now - self._timeout_s
        expired = [key for key, seen_at in self._seen_ids.items() if seen_at < cutoff]
        for key in expired:
            del self._seen_ids[key]
            ts_key = (key[0], key[1])
            self._seen_timestamps.pop(ts_key, None)

    def _prune_if_full(self) -> None:
        if len(self._seen_ids) <= self._max_entries:
            return
        # Drop the oldest entries first (simple, correctness-over-speed: this
        # only runs when a very large timeout lets the cache grow unbounded).
        for key, _ in sorted(self._seen_ids.items(), key=lambda kv: kv[1])[: len(self._seen_ids) - self._max_entries]:
            del self._seen_ids[key]

    def check(self, packet: Packet, now: float | None = None) -> ReplayCheckOutcome:
        """Return whether ``packet`` is a replay of a previously seen packet
        identity or reuses a timestamp already claimed by a different packet
        from the same node, within the configured timeout window."""
        now = time.time() if now is None else now
        self._expire(now)

        id_key = (packet.node_id, packet.timestamp, packet.sequence_number)
        if id_key in self._seen_ids:
            age_s = now - self._seen_ids[id_key]
            return ReplayCheckOutcome(
                True,
                f"duplicate packet id (node={packet.node_id}, timestamp={packet.timestamp}, "
                f"sequence={packet.sequence_number}) first seen {age_s:.2f}s ago",
            )

        ts_key = (packet.node_id, packet.timestamp)
        prior_sequence = self._seen_timestamps.get(ts_key)
        if prior_sequence is not None and prior_sequence != packet.sequence_number:
            return ReplayCheckOutcome(
                True,
                f"repeated timestamp {packet.timestamp} from node {packet.node_id} "
                f"(previously seen with sequence {prior_sequence}, now {packet.sequence_number})",
            )

        self._seen_ids[id_key] = now
        self._seen_timestamps[ts_key] = packet.sequence_number
        self._prune_if_full()
        return ReplayCheckOutcome(False)

    def reset(self) -> None:
        self._seen_ids.clear()
        self._seen_timestamps.clear()

    @property
    def stats(self) -> dict[str, int]:
        return {"tracked_ids": len(self._seen_ids), "tracked_timestamps": len(self._seen_timestamps)}
