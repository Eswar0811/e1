from __future__ import annotations

from fog.auth.engine import AuthEngine
from fog.core.processor import PacketProcessor
from fog.database.repository import PacketRepository
from fog.io.base import RawFrame
from fog.protocol.ack import AckGenerator
from fog.protocol.enums import AuthResult, PacketType, ParserFormat
from fog.replay.protection import ReplayProtector
from fog.tests.conftest import make_signed_packet


def _build_processor(auth_config, key_store, database_config):
    repo = PacketRepository(database_config)
    repo.connect()
    processor = PacketProcessor(
        auth_engine=AuthEngine(auth_config, key_store),
        replay_protector=ReplayProtector(auth_config.replay),
        repository=repo,
        ack_generator=AckGenerator(fog_node_id=1),
    )
    return processor, repo


def test_processor_accepts_valid_packet(auth_config, key_store, database_config):
    processor, repo = _build_processor(auth_config, key_store, database_config)
    packet = make_signed_packet()
    frame = RawFrame(data=packet.serialize(), format_hint=ParserFormat.BINARY)

    outcome = processor.process_frame(frame)

    assert outcome.accepted
    assert outcome.ack.packet_type == PacketType.ACK
    assert repo.count() == 1
    repo.close()


def test_processor_rejects_replay(auth_config, key_store, database_config):
    processor, repo = _build_processor(auth_config, key_store, database_config)
    packet = make_signed_packet()
    frame = RawFrame(data=packet.serialize(), format_hint=ParserFormat.BINARY)

    first = processor.process_frame(frame)
    second = processor.process_frame(frame)

    assert first.accepted
    assert not second.accepted
    assert second.auth_result == AuthResult.AUTH_REPLAY
    assert second.ack.packet_type == PacketType.REPLAY_DETECTED
    assert repo.count() == 2
    repo.close()


def test_processor_handles_parse_failure_without_crashing(auth_config, key_store, database_config):
    processor, repo = _build_processor(auth_config, key_store, database_config)
    frame = RawFrame(data=b"\x00\x01", format_hint=ParserFormat.BINARY)  # truncated garbage

    outcome = processor.process_frame(frame)

    assert not outcome.accepted
    assert outcome.packet is None
    assert outcome.ack is None
    assert repo.count() == 0
    repo.close()


def test_processor_emits_events(auth_config, key_store, database_config):
    events = []
    repo = PacketRepository(database_config)
    repo.connect()
    processor = PacketProcessor(
        auth_engine=AuthEngine(auth_config, key_store),
        replay_protector=ReplayProtector(auth_config.replay),
        repository=repo,
        ack_generator=AckGenerator(fog_node_id=1),
        on_event=events.append,
    )
    packet = make_signed_packet()
    processor.process_frame(RawFrame(data=packet.serialize(), format_hint=ParserFormat.BINARY))

    assert len(events) == 1
    assert events[0].accepted
    repo.close()


def test_processor_run_drains_source(auth_config, key_store, database_config):
    processor, repo = _build_processor(auth_config, key_store, database_config)
    frames = [
        RawFrame(data=make_signed_packet(sequence_number=i).serialize(), format_hint=ParserFormat.BINARY)
        for i in range(3)
    ]

    class ListSource:
        def __init__(self, frames):
            self._frames = list(frames)

        def receive(self, timeout=None):
            return self._frames.pop(0) if self._frames else None

    count = processor.run(ListSource(frames))
    assert count == 3
    assert repo.count() == 3
    repo.close()
