"""Packet source backed entirely by :class:`fog.simulator.TrafficGenerator` — no hardware."""

from __future__ import annotations

import random
import time

from fog.config.schema import AuthConfig, SimulationConfig
from fog.io.base import PacketSource, RawFrame
from fog.protocol.enums import ParserFormat
from fog.simulator.traffic_generator import TrafficGenerator


class SimulationPacketSource(PacketSource):
    """Generates synthetic (and labeled-attack) traffic, paced like a real radio link."""

    def __init__(self, sim_config: SimulationConfig, auth_config: AuthConfig) -> None:
        super().__init__()
        self._sim_config = sim_config
        self._auth_config = auth_config
        self._generator: TrafficGenerator | None = None
        self._rng = random.Random(sim_config.seed)

    def connect(self) -> None:
        self._generator = TrafficGenerator(self._sim_config, self._auth_config)
        self._connected = True

    def disconnect(self) -> None:
        self._generator = None
        self._connected = False

    def receive(self, timeout: float | None = None) -> RawFrame | None:
        if self._generator is None:
            raise RuntimeError("SimulationPacketSource.receive() called before connect()")
        if self._generator.is_finished():
            return None

        period = 1.0 / self._sim_config.packet_rate_hz if self._sim_config.packet_rate_hz > 0 else 0.0
        jitter = self._rng.uniform(-1, 1) * (self._sim_config.jitter_ms / 1000.0)
        time.sleep(max(0.0, period + jitter))

        frame = self._generator.generate()
        return RawFrame(
            data=frame.raw,
            format_hint=ParserFormat.BINARY,
            received_at=frame.generated_at,
            source_meta={
                "node_id": frame.node_id,
                "ground_truth_attack": frame.ground_truth_attack,
                "energy": frame.energy,
            },
        )

    def send(self, data: bytes) -> None:
        # No return channel to a simulated node; acknowledgements are logged
        # by the processor but there is nothing physical to transmit to.
        return None
