"""The Phase C software testbed: a hardware-free, multi-node LoRa network emulator.

Where :mod:`fog.simulator` produces one paced stream of synthetic traffic
for the live ``fog run``/``fog simulate`` pipeline, :mod:`fog.testbed`
emulates the *network* around many independent nodes at once — a
:class:`~fog.testbed.channel.ChannelModel` (loss, delay, jitter, corruption,
duplication, reordering) sits between them and the same reused
authentication/replay pipeline, driven by a virtual-clock discrete-event
:class:`~fog.testbed.engine.SimulationEngine` so that even a multi-day
scenario finishes in seconds of real time. See ``fog/testbed/README.md``
and ``fog/docs/simulation_guide.md`` for the full picture.
"""

from fog.testbed.channel import ChannelModel
from fog.testbed.engine import RunSummary, SimulationEngine
from fog.testbed.node import VirtualNode
from fog.testbed.packet_generator import TestbedPacketGenerator
from fog.testbed.packet_types import PacketKind
from fog.testbed.scenarios import RunResult, Scenario, ScenarioRunner, create_scenario, list_scenarios

__all__ = [
    "ChannelModel",
    "PacketKind",
    "RunResult",
    "RunSummary",
    "Scenario",
    "ScenarioRunner",
    "SimulationEngine",
    "TestbedPacketGenerator",
    "VirtualNode",
    "create_scenario",
    "list_scenarios",
]
