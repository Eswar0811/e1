"""Factory-pattern object construction for testbed runs.

Centralizes how the virtual-node population (and its deterministic key
material) gets built from a :class:`~fog.config.schema.TestbedConfig` —
mirrors the codebase's existing single-choke-point convention for swappable
construction: :func:`fog.io.factory.create_packet_source` and
:func:`fog.auth.keystore.build_key_store`.
"""

from __future__ import annotations

import hashlib
import random

from fog.auth.keystore import KeyStore, SimulatedKeyProvider
from fog.config.schema import TestbedConfig
from fog.testbed.node import VirtualNode


def derive_node_key(seed: int | None, node_id: int, key_size: int = 16) -> bytes:
    """Deterministic per-node HMAC key: the same ``(seed, node_id)`` always yields the same key.

    Lets a run spin up up to 100 nodes without needing 100 manual entries in
    ``authentication.yaml``'s ``simulated_keys`` — the limit a single-stream
    ``fog simulate`` session accepts.
    """
    material = f"testbed:{seed}:{node_id}".encode()
    return hashlib.sha256(material).digest()[:key_size]


class NodeFactory:
    """Builds the virtual-node population and a matching :class:`KeyStore` for one run."""

    def __init__(self, config: TestbedConfig, hmac_digest_size: int = 16) -> None:
        self._config = config
        self._hmac_digest_size = hmac_digest_size

    def build_nodes(self, rng: random.Random, node_count: int | None = None) -> list[VirtualNode]:
        """Construct ``node_count`` (or ``config.node_count``) independent nodes."""
        cfg = self._config
        count = node_count if node_count is not None else cfg.node_count
        schedule_base_s = 1.0 / cfg.packet_rate_hz if cfg.packet_rate_hz > 0 else 1.0

        nodes: list[VirtualNode] = []
        for offset in range(count):
            node_id = cfg.node_id_start + offset
            key = derive_node_key(cfg.seed, node_id, self._hmac_digest_size)
            nodes.append(
                VirtualNode(
                    node_id=node_id,
                    key=key,
                    energy=rng.uniform(cfg.energy.energy_start_min, cfg.energy.energy_start_max),
                    schedule_interval_s=schedule_base_s,
                    rssi_base=rng.uniform(-100.0, -50.0),
                    snr_base=rng.uniform(-2.0, 10.0),
                )
            )
        return nodes

    def build_key_store(self, nodes: list[VirtualNode]) -> KeyStore:
        """A :class:`KeyStore` backed by the exact keys just handed to ``nodes``."""
        return KeyStore(SimulatedKeyProvider({node.node_id: node.key.hex() for node in nodes}))
