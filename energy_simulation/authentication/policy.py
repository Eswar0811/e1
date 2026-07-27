"""Phase E5 -- adaptive authentication policy.

Given the node's energy state and a packet, the policy selects an
authentication tier (CRITICAL..MINIMAL) and decides whether to transmit now,
postpone, or sleep. The base tier is chosen from state-of-charge thresholds;
it is nudged one tier *up* when harvesting is strong and clamped *up* to a
per-priority floor so high-priority traffic is never under-authenticated.

The optimizer (Phase E6) may override the tier/transmit decision, but this
policy is a complete, self-contained controller on its own -- useful as the
baseline the Lyapunov optimizer is compared against.
"""

from __future__ import annotations

from dataclasses import dataclass

from energy_simulation.config.schema import AuthLevel, AuthPolicyConfig
from energy_simulation.core.models import PacketPriority

# Ordered strongest -> weakest; index arithmetic gives "one tier stronger".
_TIER_ORDER: tuple[AuthLevel, ...] = (
    AuthLevel.CRITICAL,
    AuthLevel.HIGH,
    AuthLevel.NORMAL,
    AuthLevel.LOW,
    AuthLevel.MINIMAL,
)
_TIER_INDEX: dict[AuthLevel, int] = {level: i for i, level in enumerate(_TIER_ORDER)}


def stronger(level: AuthLevel, steps: int = 1) -> AuthLevel:
    """Return the tier ``steps`` stronger (toward CRITICAL), clamped."""
    return _TIER_ORDER[max(0, _TIER_INDEX[level] - steps)]


def weaker(level: AuthLevel, steps: int = 1) -> AuthLevel:
    """Return the tier ``steps`` weaker (toward MINIMAL), clamped."""
    return _TIER_ORDER[min(len(_TIER_ORDER) - 1, _TIER_INDEX[level] + steps)]


def strongest(a: AuthLevel, b: AuthLevel) -> AuthLevel:
    """Return whichever of two tiers is stronger."""
    return a if _TIER_INDEX[a] <= _TIER_INDEX[b] else b


@dataclass(slots=True)
class PolicyDecision:
    auth_level: AuthLevel
    transmit: bool
    postpone: bool
    reason: str


class AdaptiveAuthPolicy:
    """SoC-threshold authentication controller with harvest and priority nudges."""

    def __init__(self, config: AuthPolicyConfig) -> None:
        self.config = config

    def base_level_for_soc(self, soc: float) -> AuthLevel:
        cfg = self.config
        if soc >= cfg.critical_soc:
            return AuthLevel.CRITICAL
        if soc >= cfg.high_soc:
            return AuthLevel.HIGH
        if soc >= cfg.normal_soc:
            return AuthLevel.NORMAL
        if soc >= cfg.low_soc:
            return AuthLevel.LOW
        return AuthLevel.MINIMAL

    def priority_floor(self, priority: PacketPriority) -> AuthLevel:
        """Minimum tier guaranteed for a packet priority (default MINIMAL)."""
        name = self.config.priority_floor.get(str(priority))
        return AuthLevel(name) if name else AuthLevel.MINIMAL

    def decide(
        self, soc: float, harvest_power_w: float, priority: PacketPriority, packet_is_critical: bool = False
    ) -> PolicyDecision:
        """Select tier + transmit/postpone for one packet at the current state."""
        level = self.base_level_for_soc(soc)
        reason = f"soc={soc:.2f}->{level.value}"

        # Strong harvesting funds one tier above what SoC alone would allow.
        if harvest_power_w >= self.config.harvest_boost_w and level is not AuthLevel.CRITICAL:
            level = stronger(level, 1)
            reason += f"|harvest+{harvest_power_w:.3f}W->{level.value}"

        # Never authenticate a packet below its priority floor.
        floor = self.priority_floor(priority)
        clamped = strongest(level, floor)
        if clamped is not level:
            reason += f"|priority_floor({priority.value})->{clamped.value}"
            level = clamped

        # Very low energy: defer non-critical traffic to protect the node.
        if soc < self.config.postpone_soc and not (packet_is_critical or priority is PacketPriority.HIGH):
            return PolicyDecision(auth_level=level, transmit=False, postpone=True, reason=reason + "|postpone(low-soc)")

        return PolicyDecision(auth_level=level, transmit=True, postpone=False, reason=reason)
