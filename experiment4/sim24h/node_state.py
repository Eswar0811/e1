"""Per-sensor-node runtime state for the 24h simulation: its energy store
and its :class:`~experiment4.sender_sim.SimulatedSender` (real PUF/ASCON/
ECDH, reused unchanged from :mod:`experiment4.runner`), plus a small history
of previously-sent raw frames so :mod:`experiment4.sim24h.attacks`' replay
category has something real to resend.
"""

from __future__ import annotations

import random
from collections import deque
from dataclasses import dataclass, field

from energy_simulation.storage.models import StorageDevice
from experiment4.sender_sim import SimulatedSender

#: How many of a node's most-recently-sent raw frames are kept around for
#: the replay attack to pick from -- small and bounded, not the whole day.
_REPLAY_HISTORY = 32


@dataclass(slots=True)
class NodeState:
    node_id: int
    storage: StorageDevice
    sender: SimulatedSender
    sent_frames: deque[bytes] = field(default_factory=lambda: deque(maxlen=_REPLAY_HISTORY))
    cumulative_harvested_j: float = 0.0
    cumulative_consumed_j: float = 0.0

    def record_sent_frame(self, raw: bytes) -> None:
        self.sent_frames.append(raw)

    def pick_replay_frame(self, rng: random.Random) -> bytes | None:
        if not self.sent_frames:
            return None
        return rng.choice(self.sent_frames)
