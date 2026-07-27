"""Per-simulation packet generator: picks a :class:`PacketKind` per call.

Wraps the strategy registry from :mod:`fog.testbed.packet_types` with the
weighted selection described by ``testbed.yaml``'s ``packet_mix``. Given the
same seed and the same sequence of :meth:`TestbedPacketGenerator.generate`
calls, the output is byte-for-byte reproducible — the whole engine drives
one shared :class:`random.Random` deterministically (see
:mod:`fog.testbed.engine`).
"""

from __future__ import annotations

import random

from fog.config.schema import PacketMixConfig
from fog.testbed.node import VirtualNode
from fog.testbed.packet_types import (
    GeneratedPacket,
    GenerationContext,
    PacketGenerationStrategy,
    PacketKind,
    build_strategy_registry,
)


def _weights_from_mix(mix: PacketMixConfig) -> list[tuple[PacketKind, float]]:
    return [
        (PacketKind.NORMAL, mix.normal),
        (PacketKind.CORRUPTED, mix.corrupted),
        (PacketKind.TAMPERED, mix.tampered),
        (PacketKind.REPLAY, mix.replay),
        (PacketKind.DELAYED, mix.delayed),
        (PacketKind.DUPLICATE, mix.duplicate),
        (PacketKind.OVERSIZED, mix.oversized),
        (PacketKind.EMPTY, mix.empty),
        (PacketKind.RANDOM, mix.random),
        (PacketKind.MALFORMED, mix.malformed),
    ]


class TestbedPacketGenerator:
    """Stateless combinator over :mod:`fog.testbed.packet_types` strategies."""

    __test__ = False  # not a pytest test class despite the name prefix

    def __init__(
        self,
        packet_mix: PacketMixConfig,
        rng: random.Random,
        hmac_digest_size: int = 16,
        payload_size_min: int = 8,
        payload_size_max: int = 64,
        strategies: dict[PacketKind, PacketGenerationStrategy] | None = None,
    ) -> None:
        self._weighted_kinds = _weights_from_mix(packet_mix)
        self._rng = rng
        self._hmac_digest_size = hmac_digest_size
        self._payload_size_min = payload_size_min
        self._payload_size_max = payload_size_max
        self._strategies = strategies or build_strategy_registry()

    def choose_kind(self) -> PacketKind:
        kinds = [kind for kind, _ in self._weighted_kinds]
        weights = [weight for _, weight in self._weighted_kinds]
        return self._rng.choices(kinds, weights=weights, k=1)[0]

    def generate(
        self,
        node: VirtualNode,
        *,
        kind: PacketKind | None = None,
        force_nonce_reuse: bool = False,
        force_wrong_key: bool = False,
    ) -> GeneratedPacket:
        """Build one frame for ``node``, picking a kind unless one is forced."""
        chosen = kind if kind is not None else self.choose_kind()
        ctx = GenerationContext(
            node=node,
            rng=self._rng,
            hmac_digest_size=self._hmac_digest_size,
            payload_size_min=self._payload_size_min,
            payload_size_max=self._payload_size_max,
            force_nonce_reuse=force_nonce_reuse,
            force_wrong_key=force_wrong_key,
        )
        return self._strategies[chosen].build(ctx)


__all__ = ["TestbedPacketGenerator", "GeneratedPacket", "PacketKind"]
