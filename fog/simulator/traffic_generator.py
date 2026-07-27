"""Synthetic EH-CLAP v3 traffic generator: normal packets + labeled attacks.

Produces raw wire bytes (what a real radio would hand the fog node) plus a
"ground truth" label describing what was injected, so the testbed can later
score detection accuracy against a known-correct answer. The label travels
out-of-band (in ``RawFrame.source_meta``) — it is never encoded on the wire,
since the whole point is that the fog node must detect it *without* being told.
"""

from __future__ import annotations

import random
import time
from dataclasses import dataclass

from fog.auth.crypto import compute_tag
from fog.config.schema import AuthConfig, SimulationConfig
from fog.protocol.enums import AuthLevel, PacketType
from fog.protocol.packet import Packet
from fog.simulator.node import SimulatedNode

_ATTACK_TYPES = ("replay", "bad_crc", "bad_key", "stale_timestamp")


@dataclass(slots=True)
class GeneratedFrame:
    raw: bytes
    node_id: int
    ground_truth_attack: str | None
    energy: float
    generated_at: float


class TrafficGenerator:
    """Stateful generator: one call to :meth:`generate` == one wire frame."""

    def __init__(self, sim_config: SimulationConfig, auth_config: AuthConfig) -> None:
        self._sim = sim_config
        self._auth = auth_config
        self._rng = random.Random(sim_config.seed)
        self._packet_count = 0
        self._nodes = self._build_nodes()
        self._start_time = time.time()

    def _build_nodes(self) -> dict[int, SimulatedNode]:
        node_ids = range(self._sim.node_id_start, self._sim.node_id_start + self._sim.num_nodes)
        nodes: dict[int, SimulatedNode] = {}
        for node_id in node_ids:
            hex_key = self._auth.simulated_keys.get(node_id)
            if hex_key is None:
                raise ValueError(
                    f"simulation.yaml configures node_id={node_id} but "
                    f"authentication.yaml has no simulated_keys entry for it"
                )
            nodes[node_id] = SimulatedNode(
                node_id=node_id,
                key=bytes.fromhex(hex_key),
                rssi_base=self._rng.uniform(self._sim.rssi_min, self._sim.rssi_max),
                snr_base=self._rng.uniform(self._sim.snr_min, self._sim.snr_max),
                energy=self._rng.uniform(50.0, 100.0),
            )
        return nodes

    @property
    def elapsed_s(self) -> float:
        return time.time() - self._start_time

    def is_finished(self) -> bool:
        return self._sim.duration_s is not None and self.elapsed_s >= self._sim.duration_s

    def _choose_attack(self) -> str | None:
        if self._rng.random() >= self._sim.attack_probability:
            return None
        weights = [
            self._sim.replay_attack_ratio,
            self._sim.bad_crc_ratio,
            self._sim.bad_key_ratio,
            self._sim.stale_timestamp_ratio,
        ]
        return self._rng.choices(_ATTACK_TYPES, weights=weights, k=1)[0]

    def generate(self) -> GeneratedFrame:
        self._packet_count += 1
        node = self._nodes[self._rng.choice(list(self._nodes.keys()))]
        energy = node.tick_energy(self._rng)
        rssi, snr = node.sample_channel(
            self._rng, self._sim.rssi_min, self._sim.rssi_max, self._sim.snr_min, self._sim.snr_max
        )

        is_heartbeat = self._sim.heartbeat_every_n > 0 and self._packet_count % self._sim.heartbeat_every_n == 0
        attack = None if is_heartbeat else self._choose_attack()

        if attack == "replay":
            if node.history:
                raw = self._rng.choice(node.history)
                return GeneratedFrame(raw, node.node_id, "replay", energy, time.time())
            attack = None  # nothing to replay yet; fall through to a normal packet

        payload_size = self._rng.randint(self._sim.payload_size_min, self._sim.payload_size_max)
        # Drawn from self._rng (not os.urandom) so a fixed `seed` reproduces
        # a byte-identical session — important for repeatable experiments.
        payload = self._rng.randbytes(payload_size)
        timestamp = int(time.time())
        if attack == "stale_timestamp":
            timestamp -= int(self._auth.max_timestamp_drift_s) * 5

        packet = Packet(
            node_id=node.node_id,
            packet_type=PacketType.HEARTBEAT if is_heartbeat else PacketType.DATA,
            auth_level=AuthLevel.HMAC_SHA256,
            timestamp=timestamp,
            sequence_number=node.next_sequence(),
            nonce=self._rng.randbytes(8),
            payload=payload,
            rssi=rssi,
            snr=snr,
        )

        signing_key = self._rng.randbytes(len(node.key)) if attack == "bad_key" else node.key
        packet.auth_tag = compute_tag(signing_key, packet, self._auth.hmac_digest_size).ljust(16, b"\x00")

        raw = packet.serialize()
        if attack == "bad_crc":
            raw = raw[:-2] + bytes([raw[-2] ^ 0xFF, raw[-1] ^ 0xFF])
        elif attack is None:
            node.remember(raw)

        return GeneratedFrame(raw, node.node_id, attack, energy, time.time())
