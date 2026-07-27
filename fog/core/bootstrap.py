"""One function that wires the entire fog stack together from a :class:`FogConfig`.

This is what the CLI, dashboard, and tests all call instead of hand-assembling
the auth engine, replay protector, database, source, and processor themselves.
"""

from __future__ import annotations

from dataclasses import dataclass

from fog.auth.engine import AuthEngine
from fog.auth.keystore import KeyStore, build_key_store
from fog.config.loader import FogConfig
from fog.core.processor import EventCallback, PacketProcessor
from fog.database.repository import PacketRepository
from fog.io.base import PacketSource
from fog.io.factory import create_packet_source
from fog.logger.setup import configure_logging
from fog.protocol.ack import AckGenerator
from fog.replay.protection import ReplayProtector


@dataclass(slots=True)
class FogStack:
    config: FogConfig
    key_store: KeyStore
    auth_engine: AuthEngine
    replay_protector: ReplayProtector
    repository: PacketRepository
    source: PacketSource
    processor: PacketProcessor

    def close(self) -> None:
        self.source.disconnect()
        self.repository.close()


def build_stack(config: FogConfig, on_event: EventCallback | None = None) -> FogStack:
    configure_logging(config.logging)

    key_store = build_key_store(config.auth)
    auth_engine = AuthEngine(config.auth, key_store)
    replay_protector = ReplayProtector(config.auth.replay)

    repository = PacketRepository(config.database)
    repository.connect()

    source = create_packet_source(config.app.source, simulation_config=config.simulation, auth_config=config.auth)
    source.connect()

    ack_generator = AckGenerator(fog_node_id=config.app.fog_node_id)
    processor = PacketProcessor(
        auth_engine=auth_engine,
        replay_protector=replay_protector,
        repository=repository,
        ack_generator=ack_generator,
        on_event=on_event,
        ack_sink=source.send,
    )

    return FogStack(
        config=config,
        key_store=key_store,
        auth_engine=auth_engine,
        replay_protector=replay_protector,
        repository=repository,
        source=source,
        processor=processor,
    )
