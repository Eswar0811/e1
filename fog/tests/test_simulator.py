from __future__ import annotations

from fog.protocol.packet import Packet
from fog.simulator.traffic_generator import TrafficGenerator


def test_traffic_generator_produces_deserializable_frames(simulation_config, auth_config):
    gen = TrafficGenerator(simulation_config, auth_config)
    for _ in range(20):
        frame = gen.generate()
        packet = Packet.deserialize(frame.raw)  # must not raise
        assert packet.node_id == frame.node_id


def test_traffic_generator_is_deterministic_given_seed(simulation_config, auth_config):
    gen_a = TrafficGenerator(simulation_config, auth_config)
    gen_b = TrafficGenerator(simulation_config, auth_config)
    frames_a = [gen_a.generate().raw for _ in range(10)]
    frames_b = [gen_b.generate().raw for _ in range(10)]
    assert frames_a == frames_b


def test_traffic_generator_rejects_node_without_key(simulation_config, auth_config):
    simulation_config.num_nodes = 50  # far more nodes than authentication.yaml has keys for
    try:
        TrafficGenerator(simulation_config, auth_config)
        assert False, "expected ValueError"
    except ValueError as exc:
        assert "simulated_keys" in str(exc)


def test_traffic_generator_can_inject_attacks(simulation_config, auth_config):
    simulation_config.attack_probability = 1.0
    simulation_config.heartbeat_every_n = 0
    gen = TrafficGenerator(simulation_config, auth_config)
    attacks = [gen.generate().ground_truth_attack for _ in range(30)]
    assert any(a is not None for a in attacks)
