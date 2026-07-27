"""A single virtual node in the multi-node software testbed.

Unlike :class:`fog.simulator.node.SimulatedNode` (which backs the single
hardware-free ``fog simulate`` stream), :class:`VirtualNode` carries the
extra state a network-level emulator needs to run independently of every
other node: its own transmission schedule, packet-loss probability, noise
baseline, and liveness — so scenarios like "node reboot" or "low energy"
can act on one node without touching the others.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field


@dataclass(slots=True)
class VirtualNode:
    """One independently scheduled, independently stateful sensor node."""

    node_id: int
    key: bytes
    energy: float = 100.0
    sequence_number: int = 0
    nonce_counter: int = 0
    schedule_interval_s: float = 1.0
    loss_probability: float = 0.0
    rssi_base: float = -80.0
    snr_base: float = 5.0
    alive: bool = True
    history: list[bytes] = field(default_factory=list)
    packets_sent: int = 0
    last_nonce: bytes | None = None

    def next_sequence(self) -> int:
        self.sequence_number += 1
        return self.sequence_number

    def next_nonce(self) -> bytes:
        """Monotonic 8-byte nonce: ``node_id`` (2B) || counter (6B).

        Deterministic (unlike a random nonce) so scenarios can reason
        precisely about what "nonce reuse" means for a given node.
        """
        self.nonce_counter += 1
        return (self.node_id & 0xFFFF).to_bytes(2, "big") + (self.nonce_counter & 0xFFFFFFFFFFFF).to_bytes(6, "big")

    def sample_channel(
        self, rng: random.Random, rssi_min: float, rssi_max: float, snr_min: float, snr_max: float
    ) -> tuple[float, float]:
        self.rssi_base = min(rssi_max, max(rssi_min, self.rssi_base + rng.uniform(-2.0, 2.0)))
        self.snr_base = min(snr_max, max(snr_min, self.snr_base + rng.uniform(-1.0, 1.0)))
        return round(self.rssi_base, 1), round(self.snr_base, 1)

    def tick_energy(self, rng: random.Random, tx_cost: float, harvest_min: float, harvest_max: float) -> float:
        harvested = rng.uniform(harvest_min, harvest_max)
        self.energy = max(0.0, min(100.0, self.energy - tx_cost + harvested))
        return round(self.energy, 2)

    def remember(self, raw: bytes, max_history: int = 32) -> None:
        self.history.append(raw)
        if len(self.history) > max_history:
            self.history.pop(0)

    def reboot(self) -> None:
        """Simulate a power-cycle: volatile RAM state is lost.

        The sequence counter and history reset, but ``node_id``/``key``
        (provisioned, non-volatile) and ``energy`` (physical, not RAM)
        survive — this is what makes the "node reboot" scenario a
        meaningful replay-defense test: does the fog node still reject a
        sequence number the rebooted node has already "forgotten" it used?
        """
        self.sequence_number = 0
        self.nonce_counter = 0
        self.last_nonce = None
        self.history.clear()

    def set_down(self) -> None:
        self.alive = False

    def set_up(self) -> None:
        self.alive = True
