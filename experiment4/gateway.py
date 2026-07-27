"""The gateway: forwards packets to the fog without deciding a mode or
verifying anything, per the brief ("Gateway should NOT decide mode").

Modeled on what a real LoRa gateway board actually does: it measures
RSSI/SNR of the *radio link* it just received on (the sender cannot know
this -- see ``fog.protocol.packet.Packet.signing_bytes``'s docstring, which
is exactly why RSSI/SNR are excluded from the authentication tag) and
relays the bytes onward untouched. It never parses ``auth_level``/payload
to make a decision -- only the fog's :class:`experiment4.auth_engine.Experiment4AuthEngine`
does that, per mode. No new ``fog.io`` source is added: any packet the
gateway forwards is a plain, unmodified :class:`fog.protocol.packet.Packet`,
so the existing ``fog.io`` sources (CSV/binary/serial) already know how to
carry Experiment 4 traffic to the fog.
"""

from __future__ import annotations

import random
from dataclasses import dataclass

from experiment4.config import ChannelConfig
from fog.protocol.packet import Packet, PacketDecodeError


@dataclass(slots=True)
class GatewayForwardResult:
    packet: Packet | None
    dropped: bool
    reason: str = ""


class Gateway:
    """Relays sender packets to the fog, attaching link-layer RSSI/SNR.

    ``rng`` is only used to synthesize a plausible RSSI/SNR/packet-loss for
    this software-only run's simulated radio link -- a real gateway reads
    these straight off its LoRa radio (e.g. ``Radio.GetRssi()``) instead.
    """

    def __init__(self, channel: ChannelConfig, *, seed: int | None = None) -> None:
        self._channel = channel
        self._rng = random.Random(seed)

    def forward(self, raw_frame: bytes) -> GatewayForwardResult:
        """Take a raw over-the-air frame exactly as transmitted, decide
        nothing about its contents, attach measured RSSI/SNR, and hand back
        the (still fully opaque) packet for the fog to parse/verify."""
        if self._rng.random() < self._channel.packet_loss_probability:
            return GatewayForwardResult(packet=None, dropped=True, reason="lost on the radio link")

        try:
            packet = Packet.deserialize(raw_frame)
        except PacketDecodeError as exc:
            return GatewayForwardResult(packet=None, dropped=True, reason=f"undecodable frame: {exc}")

        packet.rssi = round(self._rng.uniform(self._channel.rssi_min, self._channel.rssi_max), 1)
        packet.snr = round(self._rng.uniform(self._channel.snr_min, self._channel.snr_max), 1)
        # CRC is a hop-local integrity check that *does* cover rssi/snr
        # (see the wire-layout docstring) -- unlike auth_tag, which is
        # computed over signing_bytes() and deliberately excludes them, so
        # authenticity survives the gateway relay untouched. Refresh crc
        # for this hop; serialize() updates packet.crc as a side effect.
        packet.serialize()
        return GatewayForwardResult(packet=packet, dropped=False)
