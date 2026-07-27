"""Per-packet attack injection for the 24h simulation.

Four categories per the brief (normal/forgery/replay/tampering), drawn from
a seeded RNG so a run is fully reproducible. Each injected attack exercises
the *real*, unmodified verification path
(:class:`experiment4.auth_engine.Experiment4AuthEngine` /
:class:`fog.replay.protection.ReplayProtector`) -- nothing here re-implements
authentication or replay detection.

* **Tampering** reuses :func:`experiment4.runner._maybe_tamper` verbatim
  (payload byte-flip before serialization) -- imported, not recopied.
* **Forgery** flips a bit in ``auth_tag`` (an attacker who doesn't hold the
  key cannot produce a valid tag). FULL/NORMAL both carry a real ASCON tag
  there, so this is a distinct corruption channel from tampering. LIGHT mode
  carries no tag at all (``experiment4.auth_engine._authenticate_light``
  checks only that ``node_id`` is registered) -- forging "a tag" is
  meaningless there, so :func:`apply_forgery` falls back to a payload
  byte-flip for LIGHT packets, which is expected to be **accepted**
  (``AUTH_SUCCESS``) since LIGHT verifies nothing else. That is not a bug in
  this simulation: it is the real, measurable security cost of the
  low-power tier, and is exactly what the false-acceptance-rate figures are
  for.
* **Replay** is not exercised anywhere else in the repo despite
  :class:`fog.replay.protection.ReplayProtector` existing --
  :mod:`experiment4.sim24h.simulator` resends a node's previously-sent raw
  frame bytes verbatim rather than building a new packet, which the
  unmodified replay protector genuinely rejects.
"""

from __future__ import annotations

import random
from enum import StrEnum, unique

from experiment4.runner import _maybe_tamper as apply_tampering  # noqa: F401  (re-export, not a recopy)
from fog.protocol.packet import Packet


@unique
class AttackType(StrEnum):
    NORMAL = "Normal"
    FORGERY = "Forgery"
    REPLAY = "Replay"
    TAMPERING = "Tampering"


def draw_attack_type(rng: random.Random, weights: dict[str, float]) -> AttackType:
    """Draw one :class:`AttackType` from ``weights`` (keys:
    ``normal``/``forgery``/``replay``/``tampering``, summing to 1.0 -- see
    :class:`experiment4.sim24h.config.AttackWeights`)."""
    population = [AttackType.NORMAL, AttackType.FORGERY, AttackType.REPLAY, AttackType.TAMPERING]
    cumulative = [weights["normal"], weights["forgery"], weights["replay"], weights["tampering"]]
    return rng.choices(population, weights=cumulative, k=1)[0]


def apply_forgery(packet: Packet, rng: random.Random) -> None:
    """Corrupt ``packet.auth_tag`` in place (or, for LIGHT packets which
    carry no tag, ``packet.payload``) to model an attacker who does not hold
    the authentication key. See the module docstring for why LIGHT differs.
    """
    if any(packet.auth_tag):
        data = bytearray(packet.auth_tag)
        idx = rng.randrange(len(data))
        data[idx] ^= 0xFF
        packet.auth_tag = bytes(data)
        return
    if packet.payload:
        data = bytearray(packet.payload)
        idx = rng.randrange(len(data))
        data[idx] ^= 0xFF
        packet.payload = bytes(data)
