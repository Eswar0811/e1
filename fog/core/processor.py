"""The packet processor: the single place the pipeline stages are wired together.

    receive -> parse -> authenticate -> replay-check -> statistics ->
    database -> ack -> logging -> (optional) dashboard/callback hook

No stage's logic is duplicated elsewhere — callers that want a custom loop
(CLI, tests, dashboard) drive :class:`PacketProcessor` instead of
reimplementing this sequence.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass

from fog.auth.engine import AuthEngine
from fog.database.repository import PacketRecord, PacketRepository
from fog.io.base import PacketSource, RawFrame
from fog.logger.setup import get_logger
from fog.parser.base import PacketParser, ParseResult
from fog.protocol.ack import AckGenerator
from fog.protocol.enums import AuthResult
from fog.protocol.packet import Packet
from fog.replay.protection import ReplayProtector

_log = get_logger("core.processor")


@dataclass(slots=True)
class ProcessingOutcome:
    frame: RawFrame
    parse_result: ParseResult
    packet: Packet | None
    auth_result: AuthResult | None
    reason: str
    ack: Packet | None
    db_row_id: int | None
    latency_ms: float | None

    @property
    def accepted(self) -> bool:
        return self.auth_result == AuthResult.AUTH_SUCCESS


EventCallback = Callable[[ProcessingOutcome], None]


class PacketProcessor:
    def __init__(
        self,
        auth_engine: AuthEngine,
        replay_protector: ReplayProtector,
        repository: PacketRepository,
        ack_generator: AckGenerator,
        parser: PacketParser | None = None,
        on_event: EventCallback | None = None,
        ack_sink: Callable[[bytes], None] | None = None,
    ) -> None:
        self._auth = auth_engine
        self._replay = replay_protector
        self._repo = repository
        self._ack_gen = ack_generator
        self._parser = parser or PacketParser()
        self._on_event = on_event
        self._ack_sink = ack_sink

    def process_frame(self, frame: RawFrame) -> ProcessingOutcome:
        start = time.time()
        parse_result = self._parser.parse(frame)

        if not parse_result.ok:
            _log.warning(
                "packet parse failed: %s (%s)",
                parse_result.error.message if parse_result.error else "unknown",
                parse_result.error.category if parse_result.error else "unknown",
            )
            outcome = ProcessingOutcome(
                frame=frame,
                parse_result=parse_result,
                packet=None,
                auth_result=None,
                reason=parse_result.error.message if parse_result.error else "unparseable",
                ack=None,
                db_row_id=None,
                latency_ms=(time.time() - start) * 1000,
            )
            self._emit(outcome)
            return outcome

        packet = parse_result.packet
        assert packet is not None
        packet.metadata.source_name = str(frame.source_meta.get("source_name", "unknown"))
        if packet.metadata.ground_truth_attack is None:
            packet.metadata.ground_truth_attack = frame.source_meta.get("ground_truth_attack")
        if packet.metadata.energy is None:
            packet.metadata.energy = frame.source_meta.get("energy")

        auth_decision = self._auth.authenticate(packet)
        if auth_decision.ok:
            replay_result = self._replay.check(packet)
            final_result = replay_result.result
            reason = replay_result.reason
        else:
            final_result = auth_decision.result
            reason = auth_decision.reason

        packet.metadata.latency_ms = (time.time() - packet.metadata.arrival_time) * 1000

        record = PacketRecord.from_packet(packet, final_result, reason)
        db_row_id = self._repo.insert(record)

        ack = self._ack_gen.generate(packet, final_result, crc_ok=True)
        if self._ack_sink is not None:
            self._ack_sink(ack.serialize())

        log_extra = {"packet_id": record.packet_hash[:12], "node_id": packet.node_id}
        if final_result == AuthResult.AUTH_SUCCESS:
            _log.info("packet accepted seq=%s", packet.sequence_number, extra=log_extra)
        else:
            _log.warning("packet rejected: %s (%s)", final_result.name, reason, extra=log_extra)

        outcome = ProcessingOutcome(
            frame=frame,
            parse_result=parse_result,
            packet=packet,
            auth_result=final_result,
            reason=reason,
            ack=ack,
            db_row_id=db_row_id,
            latency_ms=packet.metadata.latency_ms,
        )
        self._emit(outcome)
        return outcome

    def _emit(self, outcome: ProcessingOutcome) -> None:
        if self._on_event is not None:
            self._on_event(outcome)

    def run(self, source: PacketSource, max_packets: int | None = None) -> int:
        """Drain ``source`` until it returns ``None`` (or ``max_packets`` is hit)."""
        processed = 0
        while max_packets is None or processed < max_packets:
            frame = source.receive()
            if frame is None:
                break
            self.process_frame(frame)
            processed += 1
        return processed
