"""The channel simulator (Phase C / C3): loss, delay, jitter, corruption,
duplication, and out-of-order delivery, applied to one already-generated
frame at a time.

:class:`ChannelModel` never touches authentication/replay logic — it only
decides *whether* and *when* a frame from :mod:`fog.testbed.packet_generator`
arrives, and whether the channel itself introduced noise (as distinct from
an application-level "corrupted"/"tampered" packet kind). That separation
keeps the two corruption sources independently measurable in
:mod:`fog.testbed.analytics`.
"""

from __future__ import annotations

import random
from dataclasses import dataclass

from fog.config.schema import ChannelModelConfig
from fog.testbed.packet_types import GeneratedPacket


@dataclass(slots=True)
class ChannelOutcome:
    """Ground truth describing what the channel did to one frame."""

    delivered: bool
    drop_reason: str | None
    delay_ms: float
    jitter_ms: float
    corrupted: bool
    duplicate: bool
    out_of_order: bool


@dataclass(slots=True)
class ChannelDelivery:
    """One physical arrival produced from a single transmission (0..2 of these)."""

    raw: bytes
    arrival_offset_s: float
    outcome: ChannelOutcome


class ChannelModel:
    """Applies configurable, probabilistic radio-channel impairments."""

    def __init__(self, config: ChannelModelConfig, rng: random.Random) -> None:
        self._config = config
        self._rng = rng

    def transmit(self, generated: GeneratedPacket) -> list[ChannelDelivery]:
        """Return 0 (dropped), 1 (normal), or 2 (duplicated) deliveries."""
        cfg = self._config

        if self._rng.random() < cfg.loss_probability:
            return [
                ChannelDelivery(
                    raw=generated.raw,
                    arrival_offset_s=0.0,
                    outcome=ChannelOutcome(
                        delivered=False,
                        drop_reason="channel_loss",
                        delay_ms=0.0,
                        jitter_ms=0.0,
                        corrupted=False,
                        duplicate=False,
                        out_of_order=False,
                    ),
                )
            ]

        base_delay_ms = self._rng.uniform(cfg.delay_ms_min, cfg.delay_ms_max) + generated.delay_hint_ms
        jitter_ms = self._rng.uniform(-cfg.jitter_ms, cfg.jitter_ms)
        out_of_order = self._rng.random() < cfg.out_of_order_probability
        if out_of_order:
            # Pull the arrival forward so it can overtake packets sent just
            # before it — the engine's arrival-time priority queue naturally
            # reorders delivery once this offset is small enough.
            jitter_ms -= cfg.jitter_ms + abs(jitter_ms)
        arrival_offset_s = max(0.0, (base_delay_ms + jitter_ms) / 1000.0)

        raw = generated.raw
        corrupted = generated.parseable and self._rng.random() < cfg.corruption_probability
        if corrupted and raw:
            mutable = bytearray(raw)
            idx = self._rng.randrange(len(mutable))
            mutable[idx] ^= 0xFF
            raw = bytes(mutable)

        deliveries = [
            ChannelDelivery(
                raw=raw,
                arrival_offset_s=arrival_offset_s,
                outcome=ChannelOutcome(
                    delivered=True,
                    drop_reason=None,
                    delay_ms=base_delay_ms,
                    jitter_ms=jitter_ms,
                    corrupted=corrupted,
                    duplicate=False,
                    out_of_order=out_of_order,
                ),
            )
        ]

        if self._rng.random() < cfg.duplicate_probability:
            dup_offset = arrival_offset_s + self._rng.uniform(0.001, 0.05)
            deliveries.append(
                ChannelDelivery(
                    raw=raw,
                    arrival_offset_s=dup_offset,
                    outcome=ChannelOutcome(
                        delivered=True,
                        drop_reason=None,
                        delay_ms=base_delay_ms,
                        jitter_ms=jitter_ms,
                        corrupted=corrupted,
                        duplicate=True,
                        out_of_order=False,
                    ),
                )
            )

        return deliveries
