"""The ten packet-generation strategies (Phase C / C2).

Each :class:`PacketGenerationStrategy` is a Strategy-pattern implementation
of "how to build the next wire frame for a node." :class:`fog.testbed.
packet_generator.TestbedPacketGenerator` holds one instance per
:class:`PacketKind` and picks among them by weighted random choice
(``testbed.yaml``'s ``packet_mix``).

``ground_truth_attack`` follows the same convention as
:mod:`fog.simulator.traffic_generator`: it is set only for frames that
represent something a well-behaved authentication/replay pipeline should
reject (corrupted, tampered, replay, malformed, random, and the nonce-reuse/
wrong-key modifiers on an otherwise normal packet). Structurally unusual but
non-malicious edge cases (empty, oversized, delayed, duplicate) leave it
``None`` — they exercise robustness, not attack detection, and mixing them
into detection-accuracy scoring would understate precision/recall on actual
attacks.
"""

from __future__ import annotations

import random
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass
from enum import StrEnum

from fog.auth.crypto import compute_tag
from fog.protocol.enums import AuthLevel, PacketType
from fog.protocol.packet import AUTH_TAG_LEN, Packet
from fog.testbed.node import VirtualNode


class PacketKind(StrEnum):
    """The ten packet kinds required by Phase C / C2."""

    NORMAL = "normal"
    CORRUPTED = "corrupted"
    TAMPERED = "tampered"
    REPLAY = "replay"
    DELAYED = "delayed"
    DUPLICATE = "duplicate"
    OVERSIZED = "oversized"
    EMPTY = "empty"
    RANDOM = "random"
    MALFORMED = "malformed"


@dataclass(slots=True)
class GenerationContext:
    """Everything a strategy needs to build one frame for one node."""

    node: VirtualNode
    rng: random.Random
    hmac_digest_size: int = 16
    payload_size_min: int = 8
    payload_size_max: int = 64
    force_nonce_reuse: bool = False
    force_wrong_key: bool = False


@dataclass(slots=True)
class GeneratedPacket:
    """One synthetic wire frame plus the ground truth needed to score it."""

    raw: bytes
    kind: PacketKind
    node_id: int
    ground_truth_attack: str | None
    delay_hint_ms: float = 0.0
    parseable: bool = True
    notes: str = ""


def _random_payload(ctx: GenerationContext) -> bytes:
    size = ctx.rng.randint(ctx.payload_size_min, ctx.payload_size_max)
    return ctx.rng.randbytes(size)


def _wrong_key(key: bytes, rng: random.Random) -> bytes:
    return rng.randbytes(len(key))


def _build_signed_packet(
    ctx: GenerationContext, payload: bytes | None = None, timestamp_offset_s: float = 0.0
) -> Packet:
    """Build and HMAC-sign one otherwise-well-formed packet for ``ctx.node``.

    Honors ``force_nonce_reuse``/``force_wrong_key`` so :class:`NormalPacketStrategy`
    and the nonce-reuse / auth-failure scenarios can share this exact logic.

    ``timestamp_offset_s`` backdates ``packet.timestamp`` at the moment of
    signing (rather than relying on real wall-clock elapse) so that staleness
    is deterministically testable against :meth:`fog.auth.engine.AuthEngine.
    verifyTimestamp` even though the engine's discrete-event loop runs a
    whole simulated session in a burst of real time — see
    :class:`DelayedPacketStrategy`.
    """
    node = ctx.node
    reuse_nonce = ctx.force_nonce_reuse and node.last_nonce is not None
    nonce = node.last_nonce if reuse_nonce else node.next_nonce()
    if not reuse_nonce:
        node.last_nonce = nonce

    packet = Packet(
        node_id=node.node_id,
        packet_type=PacketType.DATA,
        auth_level=AuthLevel.HMAC_SHA256,
        timestamp=int(time.time() - timestamp_offset_s),
        sequence_number=node.next_sequence(),
        nonce=nonce,
        payload=payload if payload is not None else _random_payload(ctx),
    )
    signing_key = _wrong_key(node.key, ctx.rng) if ctx.force_wrong_key else node.key
    packet.auth_tag = compute_tag(signing_key, packet, ctx.hmac_digest_size).ljust(AUTH_TAG_LEN, b"\x00")
    return packet


class PacketGenerationStrategy(ABC):
    """Strategy-pattern base: one implementation per :class:`PacketKind`."""

    kind: PacketKind

    @abstractmethod
    def build(self, ctx: GenerationContext) -> GeneratedPacket:
        """Produce one :class:`GeneratedPacket` for ``ctx.node``."""


class NormalPacketStrategy(PacketGenerationStrategy):
    """A correctly authenticated data packet — the pipeline's happy path."""

    kind = PacketKind.NORMAL

    def build(self, ctx: GenerationContext) -> GeneratedPacket:
        packet = _build_signed_packet(ctx)
        raw = packet.serialize()
        ctx.node.remember(raw)
        ground_truth = None
        if ctx.force_nonce_reuse:
            ground_truth = "nonce_reuse"
        elif ctx.force_wrong_key:
            ground_truth = "bad_key"
        return GeneratedPacket(raw=raw, kind=self.kind, node_id=ctx.node.node_id, ground_truth_attack=ground_truth)


class CorruptedPacketStrategy(PacketGenerationStrategy):
    """A well-formed, correctly signed packet with its trailing CRC flipped."""

    kind = PacketKind.CORRUPTED

    def build(self, ctx: GenerationContext) -> GeneratedPacket:
        packet = _build_signed_packet(ctx)
        raw = bytearray(packet.serialize())
        raw[-2] ^= 0xFF
        raw[-1] ^= 0xFF
        return GeneratedPacket(
            raw=bytes(raw), kind=self.kind, node_id=ctx.node.node_id, ground_truth_attack="corrupted"
        )


class TamperedPacketStrategy(PacketGenerationStrategy):
    """Payload mutated *after* signing, CRC recomputed — an in-flight MITM bit-flip.

    The CRC is internally consistent (an attacker without the HMAC key can
    still recompute it), so this frame is only catchable by the HMAC tag
    check, not the integrity/CRC check — a meaningfully different failure
    mode than :class:`CorruptedPacketStrategy`.
    """

    kind = PacketKind.TAMPERED

    def build(self, ctx: GenerationContext) -> GeneratedPacket:
        packet = _build_signed_packet(ctx)
        mutable_payload = bytearray(packet.payload) or bytearray(b"\x00")
        idx = ctx.rng.randrange(len(mutable_payload))
        mutable_payload[idx] ^= 0xFF
        packet.payload = bytes(mutable_payload)
        raw = packet.serialize()  # recomputes CRC over the mutated payload + stale tag
        return GeneratedPacket(raw=raw, kind=self.kind, node_id=ctx.node.node_id, ground_truth_attack="tampered")


class ReplayPacketStrategy(PacketGenerationStrategy):
    """Re-transmits a previously observed, otherwise-legitimate frame verbatim."""

    kind = PacketKind.REPLAY

    def build(self, ctx: GenerationContext) -> GeneratedPacket:
        node = ctx.node
        if not node.history:
            return NormalPacketStrategy().build(ctx)
        raw = ctx.rng.choice(node.history)
        return GeneratedPacket(raw=raw, kind=self.kind, node_id=node.node_id, ground_truth_attack="replay")


class DelayedPacketStrategy(PacketGenerationStrategy):
    """A legitimate packet flagged to arrive much later than it was sent.

    The timestamp is backdated by the same amount at signing time, so the
    staleness is real from the fog node's point of view even though the
    engine's discrete-event loop executes far faster than real time.
    """

    kind = PacketKind.DELAYED

    def build(self, ctx: GenerationContext) -> GeneratedPacket:
        extra_delay_ms = ctx.rng.uniform(500.0, 5000.0)
        packet = _build_signed_packet(ctx, timestamp_offset_s=extra_delay_ms / 1000.0)
        raw = packet.serialize()
        ctx.node.remember(raw)
        return GeneratedPacket(
            raw=raw, kind=self.kind, node_id=ctx.node.node_id, ground_truth_attack=None, delay_hint_ms=extra_delay_ms
        )


class DuplicatePacketStrategy(PacketGenerationStrategy):
    """Sends the immediately preceding legitimate frame a second time."""

    kind = PacketKind.DUPLICATE

    def build(self, ctx: GenerationContext) -> GeneratedPacket:
        node = ctx.node
        if not node.history:
            return NormalPacketStrategy().build(ctx)
        raw = node.history[-1]
        return GeneratedPacket(raw=raw, kind=self.kind, node_id=node.node_id, ground_truth_attack=None)


class OversizedPacketStrategy(PacketGenerationStrategy):
    """A structurally valid packet with a much larger-than-normal payload."""

    kind = PacketKind.OVERSIZED

    def build(self, ctx: GenerationContext) -> GeneratedPacket:
        size = ctx.rng.randint(max(2000, ctx.payload_size_max * 20), 20000)
        payload = ctx.rng.randbytes(size)
        packet = _build_signed_packet(ctx, payload=payload)
        raw = packet.serialize()
        ctx.node.remember(raw)
        return GeneratedPacket(raw=raw, kind=self.kind, node_id=ctx.node.node_id, ground_truth_attack=None)


class EmptyPacketStrategy(PacketGenerationStrategy):
    """A structurally valid, correctly signed packet with a zero-length payload."""

    kind = PacketKind.EMPTY

    def build(self, ctx: GenerationContext) -> GeneratedPacket:
        packet = _build_signed_packet(ctx, payload=b"")
        raw = packet.serialize()
        ctx.node.remember(raw)
        return GeneratedPacket(raw=raw, kind=self.kind, node_id=ctx.node.node_id, ground_truth_attack=None)


class RandomPacketStrategy(PacketGenerationStrategy):
    """Pure noise on the wire — no relation to the EH-CLAP v3 packet structure."""

    kind = PacketKind.RANDOM

    def build(self, ctx: GenerationContext) -> GeneratedPacket:
        raw = ctx.rng.randbytes(ctx.rng.randint(10, 120))
        return GeneratedPacket(
            raw=raw, kind=self.kind, node_id=ctx.node.node_id, ground_truth_attack="random", parseable=False
        )


class MalformedPacketStrategy(PacketGenerationStrategy):
    """A legitimate frame truncated below the minimum decodable length."""

    kind = PacketKind.MALFORMED

    def build(self, ctx: GenerationContext) -> GeneratedPacket:
        packet = _build_signed_packet(ctx)
        full = packet.serialize()
        cut = ctx.rng.randint(1, max(1, len(full) - 4))
        raw = full[:cut]
        return GeneratedPacket(
            raw=raw, kind=self.kind, node_id=ctx.node.node_id, ground_truth_attack="malformed", parseable=False
        )


def build_strategy_registry() -> dict[PacketKind, PacketGenerationStrategy]:
    """Factory: one strategy instance per :class:`PacketKind`."""
    strategies: list[PacketGenerationStrategy] = [
        NormalPacketStrategy(),
        CorruptedPacketStrategy(),
        TamperedPacketStrategy(),
        ReplayPacketStrategy(),
        DelayedPacketStrategy(),
        DuplicatePacketStrategy(),
        OversizedPacketStrategy(),
        EmptyPacketStrategy(),
        RandomPacketStrategy(),
        MalformedPacketStrategy(),
    ]
    return {strategy.kind: strategy for strategy in strategies}
