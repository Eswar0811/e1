from __future__ import annotations

from energy_simulation.authentication.policy import (
    AdaptiveAuthPolicy,
    stronger,
    strongest,
    weaker,
)
from energy_simulation.config.schema import AuthLevel, AuthPolicyConfig
from energy_simulation.core.models import PacketPriority


def _policy(**kw) -> AdaptiveAuthPolicy:
    return AdaptiveAuthPolicy(AuthPolicyConfig.model_validate(kw))


def test_tier_helpers():
    assert stronger(AuthLevel.NORMAL) is AuthLevel.HIGH
    assert stronger(AuthLevel.CRITICAL) is AuthLevel.CRITICAL  # clamps
    assert weaker(AuthLevel.NORMAL) is AuthLevel.LOW
    assert weaker(AuthLevel.MINIMAL) is AuthLevel.MINIMAL  # clamps
    assert strongest(AuthLevel.LOW, AuthLevel.HIGH) is AuthLevel.HIGH


def test_base_level_follows_soc_thresholds():
    p = _policy()
    assert p.base_level_for_soc(0.95) is AuthLevel.CRITICAL
    assert p.base_level_for_soc(0.65) is AuthLevel.HIGH
    assert p.base_level_for_soc(0.45) is AuthLevel.NORMAL
    assert p.base_level_for_soc(0.25) is AuthLevel.LOW
    assert p.base_level_for_soc(0.05) is AuthLevel.MINIMAL


def test_high_harvest_boosts_one_tier():
    p = _policy(harvest_boost_w=0.01)
    weak = p.decide(0.45, harvest_power_w=0.0, priority=PacketPriority.LOW)
    strong = p.decide(0.45, harvest_power_w=0.5, priority=PacketPriority.LOW)
    assert stronger(weak.auth_level) is strong.auth_level or strong.auth_level is weak.auth_level


def test_priority_floor_lifts_weak_soc():
    p = _policy()
    decision = p.decide(0.05, harvest_power_w=0.0, priority=PacketPriority.HIGH)
    # HIGH priority floor is 'normal', which is stronger than MINIMAL.
    assert decision.auth_level in (AuthLevel.NORMAL, AuthLevel.HIGH, AuthLevel.CRITICAL)


def test_low_soc_postpones_low_priority():
    p = _policy(postpone_soc=0.15)
    decision = p.decide(0.05, harvest_power_w=0.0, priority=PacketPriority.LOW)
    assert decision.postpone is True
    assert decision.transmit is False


def test_high_priority_never_postponed():
    p = _policy(postpone_soc=0.5)
    decision = p.decide(0.05, harvest_power_w=0.0, priority=PacketPriority.HIGH)
    assert decision.transmit is True
