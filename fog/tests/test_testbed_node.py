"""Tests for fog.testbed.node.VirtualNode."""

from __future__ import annotations

import random

from fog.testbed.node import VirtualNode


def _node(**overrides) -> VirtualNode:
    defaults = dict(node_id=1, key=b"\x00" * 16)
    defaults.update(overrides)
    return VirtualNode(**defaults)


def test_next_sequence_increments():
    node = _node()
    assert node.next_sequence() == 1
    assert node.next_sequence() == 2
    assert node.sequence_number == 2


def test_next_nonce_is_monotonic_and_node_scoped():
    node = _node(node_id=7)
    first = node.next_nonce()
    second = node.next_nonce()
    assert first != second
    assert len(first) == 8
    assert first[:2] == (7).to_bytes(2, "big")
    assert int.from_bytes(second[2:], "big") == int.from_bytes(first[2:], "big") + 1


def test_sample_channel_clamped_to_range():
    node = _node(rssi_base=-80.0, snr_base=5.0)
    rng = random.Random(1)
    for _ in range(200):
        rssi, snr = node.sample_channel(rng, rssi_min=-90.0, rssi_max=-85.0, snr_min=0.0, snr_max=2.0)
        assert -90.0 <= rssi <= -85.0
        assert 0.0 <= snr <= 2.0


def test_tick_energy_clamped_to_0_100():
    node = _node(energy=1.0)
    rng = random.Random(2)
    for _ in range(50):
        energy = node.tick_energy(rng, tx_cost=100.0, harvest_min=0.0, harvest_max=0.0)
        assert energy == 0.0
    node.energy = 99.0
    for _ in range(50):
        energy = node.tick_energy(rng, tx_cost=0.0, harvest_min=100.0, harvest_max=100.0)
        assert energy == 100.0


def test_remember_bounds_history():
    node = _node()
    for i in range(40):
        node.remember(bytes([i]), max_history=5)
    assert len(node.history) == 5
    assert node.history[-1] == bytes([39])


def test_reboot_resets_volatile_state_but_keeps_identity():
    node = _node(node_id=3, key=b"\xab" * 16, energy=42.0)
    node.next_sequence()
    node.next_nonce()
    node.remember(b"abc")
    node.reboot()
    assert node.sequence_number == 0
    assert node.nonce_counter == 0
    assert node.last_nonce is None
    assert node.history == []
    # Identity and physical state survive a reboot.
    assert node.node_id == 3
    assert node.key == b"\xab" * 16
    assert node.energy == 42.0


def test_set_down_and_up():
    node = _node()
    assert node.alive is True
    node.set_down()
    assert node.alive is False
    node.set_up()
    assert node.alive is True
