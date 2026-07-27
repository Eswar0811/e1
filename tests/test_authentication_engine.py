from __future__ import annotations

from authentication.authentication_engine import AuthenticationEngine
from authentication.config import AuthenticationConfig, AuthenticationMode
from authentication.energy_monitor import EnergyReading
from authentication.rf_authenticator import RFIdentificationResult

NORMAL_ENERGY = EnergyReading(voltage_v=3.7, current_a=0.03, power_w=0.111)
LOW_ENERGY = EnergyReading(voltage_v=3.0, current_a=0.03, power_w=0.09)


def _engine() -> AuthenticationEngine:
    return AuthenticationEngine(AuthenticationConfig())


def test_protocol_failure_is_rejected_before_anything_else() -> None:
    decision = _engine().decide(
        node_id=1, protocol_auth_ok=False, protocol_reason="bad tag", rf_result=None, energy_reading=None
    )
    assert not decision.accepted
    assert "protocol authentication failed" in decision.reason
    assert decision.rf_confidence is None


def test_replay_detected_is_rejected() -> None:
    decision = _engine().decide(
        node_id=1,
        protocol_auth_ok=True,
        protocol_reason="",
        rf_result=None,
        energy_reading=NORMAL_ENERGY,
        replay_ok=False,
        replay_reason="duplicate",
    )
    assert not decision.accepted
    assert "replay detected" in decision.reason


def test_energy_below_floor_is_rejected() -> None:
    decision = _engine().decide(
        node_id=1,
        protocol_auth_ok=True,
        protocol_reason="",
        rf_result=None,
        energy_reading=EnergyReading(voltage_v=1.0, current_a=0.01, power_w=0.01),
        mode=AuthenticationMode.NORMAL,
    )
    assert not decision.accepted
    assert "energy below floor" in decision.reason


def test_matching_high_confidence_is_accepted() -> None:
    rf = RFIdentificationResult(predicted_node="node1", confidence=0.97, burst_found=True)
    decision = _engine().decide(
        node_id=1, protocol_auth_ok=True, protocol_reason="", rf_result=rf, energy_reading=NORMAL_ENERGY,
        mode=AuthenticationMode.NORMAL,
    )
    assert decision.accepted
    assert decision.rf_match is True
    assert decision.rf_confidence == 0.97


def test_rf_mismatch_is_rejected_even_with_high_confidence() -> None:
    rf = RFIdentificationResult(predicted_node="node2", confidence=0.99, burst_found=True)
    decision = _engine().decide(
        node_id=1, protocol_auth_ok=True, protocol_reason="", rf_result=rf, energy_reading=NORMAL_ENERGY,
        mode=AuthenticationMode.NORMAL,
    )
    assert not decision.accepted
    assert decision.rf_match is False
    assert "mismatch" in decision.reason


def test_low_confidence_rejected_in_high_security_mode() -> None:
    rf = RFIdentificationResult(predicted_node="node1", confidence=0.96, burst_found=True)
    decision = _engine().decide(
        node_id=1, protocol_auth_ok=True, protocol_reason="", rf_result=rf, energy_reading=NORMAL_ENERGY,
        mode=AuthenticationMode.HIGH_SECURITY,
    )
    assert not decision.accepted
    assert decision.confidence_threshold_used == 0.98


def test_same_confidence_accepted_in_low_energy_mode() -> None:
    rf = RFIdentificationResult(predicted_node="node1", confidence=0.91, burst_found=True)
    decision = _engine().decide(
        node_id=1, protocol_auth_ok=True, protocol_reason="", rf_result=rf, energy_reading=LOW_ENERGY,
        mode=AuthenticationMode.LOW_ENERGY,
    )
    assert decision.accepted
    assert decision.confidence_threshold_used == 0.90


def test_rf_unavailable_rejected_in_normal_mode() -> None:
    rf = RFIdentificationResult(predicted_node=None, confidence=0.0, burst_found=False, error="no burst")
    decision = _engine().decide(
        node_id=1, protocol_auth_ok=True, protocol_reason="", rf_result=rf, energy_reading=NORMAL_ENERGY,
        mode=AuthenticationMode.NORMAL,
    )
    assert not decision.accepted
    assert "RF identification unavailable" in decision.reason


def test_rf_unavailable_falls_back_to_protocol_in_low_energy_mode() -> None:
    rf = RFIdentificationResult(predicted_node=None, confidence=0.0, burst_found=False, error="no burst")
    decision = _engine().decide(
        node_id=1, protocol_auth_ok=True, protocol_reason="", rf_result=rf, energy_reading=LOW_ENERGY,
        mode=AuthenticationMode.LOW_ENERGY,
    )
    assert decision.accepted
    assert "low-energy fallback" in decision.reason


def _adaptive_engine() -> AuthenticationEngine:
    return AuthenticationEngine(AuthenticationConfig(authentication_mode=AuthenticationMode.ADAPTIVE))


def test_adaptive_mode_resolves_to_low_energy_below_threshold() -> None:
    resolved = _adaptive_engine().resolve_mode(LOW_ENERGY)
    assert resolved is AuthenticationMode.LOW_ENERGY


def test_adaptive_mode_resolves_to_normal_above_threshold() -> None:
    resolved = _adaptive_engine().resolve_mode(NORMAL_ENERGY)
    assert resolved is AuthenticationMode.NORMAL


def test_adaptive_mode_with_no_energy_reading_defaults_normal() -> None:
    assert _adaptive_engine().resolve_mode(None) is AuthenticationMode.NORMAL


def test_non_adaptive_mode_is_returned_unchanged_regardless_of_energy() -> None:
    engine = _engine()  # default config mode is NORMAL, not adaptive
    assert engine.resolve_mode(LOW_ENERGY) is AuthenticationMode.NORMAL


def test_require_rf_match_false_ignores_node_mismatch() -> None:
    config = AuthenticationConfig(require_rf_match=False)
    engine = AuthenticationEngine(config)
    rf = RFIdentificationResult(predicted_node="node2", confidence=0.99, burst_found=True)
    decision = engine.decide(
        node_id=1, protocol_auth_ok=True, protocol_reason="", rf_result=rf, energy_reading=NORMAL_ENERGY,
        mode=AuthenticationMode.NORMAL,
    )
    assert decision.accepted
    assert decision.rf_match is True
