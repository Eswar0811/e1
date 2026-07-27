"""Hardware-free traffic generation: simulated nodes producing labeled wire frames."""

from fog.simulator.node import SimulatedNode
from fog.simulator.traffic_generator import GeneratedFrame, TrafficGenerator

__all__ = ["GeneratedFrame", "SimulatedNode", "TrafficGenerator"]
