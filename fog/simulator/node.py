"""A single simulated energy-harvesting sensor node."""

from __future__ import annotations

import random
from dataclasses import dataclass, field


@dataclass(slots=True)
class SimulatedNode:
    node_id: int
    key: bytes
    sequence_number: int = 0
    rssi_base: float = -80.0
    snr_base: float = 5.0
    energy: float = field(default=100.0)
    history: list[bytes] = field(default_factory=list)  # serialized packets sent, for replay attacks

    def next_sequence(self) -> int:
        self.sequence_number += 1
        return self.sequence_number

    def sample_channel(
        self, rng: random.Random, rssi_min: float, rssi_max: float, snr_min: float, snr_max: float
    ) -> tuple[float, float]:
        self.rssi_base = min(rssi_max, max(rssi_min, self.rssi_base + rng.uniform(-2.0, 2.0)))
        self.snr_base = min(snr_max, max(snr_min, self.snr_base + rng.uniform(-1.0, 1.0)))
        return round(self.rssi_base, 1), round(self.snr_base, 1)

    def tick_energy(self, rng: random.Random, tx_cost: float = 3.0, harvest_rate: float = 4.0) -> float:
        harvested = rng.uniform(0.0, harvest_rate)
        self.energy = max(0.0, min(100.0, self.energy - tx_cost + harvested))
        return round(self.energy, 2)

    def remember(self, raw: bytes, max_history: int = 32) -> None:
        self.history.append(raw)
        if len(self.history) > max_history:
            self.history.pop(0)
