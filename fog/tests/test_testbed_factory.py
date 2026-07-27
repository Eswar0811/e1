"""Tests for fog.testbed.factory (NodeFactory + deterministic key derivation)."""

from __future__ import annotations

import random

from fog.config.schema import TestbedConfig
from fog.testbed.factory import NodeFactory, derive_node_key


def test_derive_node_key_deterministic_given_same_seed_and_node_id():
    assert derive_node_key(42, 1) == derive_node_key(42, 1)


def test_derive_node_key_differs_per_node_and_seed():
    assert derive_node_key(42, 1) != derive_node_key(42, 2)
    assert derive_node_key(42, 1) != derive_node_key(43, 1)


def test_build_nodes_creates_requested_count_with_sequential_ids():
    cfg = TestbedConfig(node_count=5, node_id_start=10, packet_rate_hz=2.0)
    factory = NodeFactory(cfg)
    nodes = factory.build_nodes(random.Random(1))
    assert [n.node_id for n in nodes] == [10, 11, 12, 13, 14]
    assert all(n.schedule_interval_s == 0.5 for n in nodes)


def test_build_nodes_reproducible_given_same_seed():
    cfg = TestbedConfig(node_count=10, seed=555)
    nodes_a = NodeFactory(cfg).build_nodes(random.Random(555))
    nodes_b = NodeFactory(cfg).build_nodes(random.Random(555))
    assert [n.key for n in nodes_a] == [n.key for n in nodes_b]
    assert [n.energy for n in nodes_a] == [n.energy for n in nodes_b]


def test_build_key_store_matches_node_keys():
    cfg = TestbedConfig(node_count=3, node_id_start=1)
    factory = NodeFactory(cfg)
    nodes = factory.build_nodes(random.Random(1))
    key_store = factory.build_key_store(nodes)
    for node in nodes:
        assert key_store.get_key(node.node_id) == node.key
    assert key_store.has_key(9999) is False


def test_node_count_override_independent_of_config():
    cfg = TestbedConfig(node_count=5)
    factory = NodeFactory(cfg)
    nodes = factory.build_nodes(random.Random(1), node_count=100)
    assert len(nodes) == 100
