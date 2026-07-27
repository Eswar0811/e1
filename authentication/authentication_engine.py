"""Phase H2/H5 -- fuses protocol authentication, RF confidence, and energy
context into one accept/reject decision.

    IF   protocol authentication succeeded (fog.auth.engine.AuthEngine +
         fog.replay.protection.ReplayProtector, run upstream inside
         fog.core.processor.PacketProcessor)
    AND  not flagged by authentication.replay_detector.ReplayDetector
    AND  the live energy reading clears energy.energy_threshold
    AND  the CNN's predicted node matches the packet's claimed node_id
    AND  RF confidence (Cphi) >= the active mode's confidence_threshold
    THEN accept, ELSE reject (with the first failing reason recorded).

The confidence bar is mode-dependent (Phase H5): HIGH_SECURITY is strictest,
LOW_ENERGY is most lenient. In ``authentication_mode: adaptive`` (the
default), the mode itself is chosen per packet from the live voltage
reading -- this is what makes the "Adaptive authentication modes" bullet
already checked off for Phase A-G apply to the *RF* layer too.
"""

from __future__ import annotations

from dataclasses import dataclass

from authentication.config import AuthenticationConfig, AuthenticationMode
from authentication.energy_monitor import EnergyReading
from authentication.rf_authenticator import RFIdentificationResult


@dataclass(slots=True)
class FusedAuthenticationDecision:
    """The final accept/reject decision plus every input that produced it."""

    accepted: bool
    reason: str
    mode: AuthenticationMode
    confidence_threshold_used: float
    protocol_auth_ok: bool
    replay_ok: bool
    energy_ok: bool
    rf_match: bool | None
    rf_confidence: float | None

    @property
    def result_label(self) -> str:
        return "ACCEPT" if self.accepted else "REJECT"


class AuthenticationEngine:
    """Stateless fusion policy, configured once from ``configs/authentication.yaml``."""

    def __init__(self, config: AuthenticationConfig) -> None:
        self._config = config

    def resolve_mode(self, energy_reading: EnergyReading | None) -> AuthenticationMode:
        """Resolve ``authentication_mode: adaptive`` to a concrete mode from the
        live voltage reading; any other configured mode is returned as-is."""
        configured = self._config.authentication_mode
        if configured is not AuthenticationMode.ADAPTIVE:
            return configured
        if energy_reading is not None and energy_reading.voltage_v < self._config.energy.energy_threshold:
            return AuthenticationMode.LOW_ENERGY
        return AuthenticationMode.NORMAL

    def decide(
        self,
        *,
        node_id: int,
        protocol_auth_ok: bool,
        protocol_reason: str,
        rf_result: RFIdentificationResult | None,
        energy_reading: EnergyReading | None,
        replay_ok: bool = True,
        replay_reason: str = "",
        mode: AuthenticationMode | None = None,
    ) -> FusedAuthenticationDecision:
        resolved_mode = mode if mode is not None else self.resolve_mode(energy_reading)
        threshold_mode = AuthenticationMode.NORMAL if resolved_mode is AuthenticationMode.ADAPTIVE else resolved_mode
        threshold = self._config.confidence_threshold.for_mode(threshold_mode)

        energy_ok = True if energy_reading is None else energy_reading.voltage_v >= self._config.energy.min_voltage_v

        if not protocol_auth_ok:
            return FusedAuthenticationDecision(
                accepted=False,
                reason=f"protocol authentication failed: {protocol_reason}",
                mode=resolved_mode,
                confidence_threshold_used=threshold,
                protocol_auth_ok=False,
                replay_ok=replay_ok,
                energy_ok=energy_ok,
                rf_match=None,
                rf_confidence=None,
            )

        if not replay_ok:
            return FusedAuthenticationDecision(
                accepted=False,
                reason=f"replay detected: {replay_reason}",
                mode=resolved_mode,
                confidence_threshold_used=threshold,
                protocol_auth_ok=True,
                replay_ok=False,
                energy_ok=energy_ok,
                rf_match=None,
                rf_confidence=None,
            )

        if not energy_ok:
            return FusedAuthenticationDecision(
                accepted=False,
                reason=(
                    f"energy below floor: {energy_reading.voltage_v:.3f}V < "
                    f"{self._config.energy.min_voltage_v:.3f}V"
                ),
                mode=resolved_mode,
                confidence_threshold_used=threshold,
                protocol_auth_ok=True,
                replay_ok=True,
                energy_ok=False,
                rf_match=None,
                rf_confidence=None,
            )

        rf_available = rf_result is not None and rf_result.ok
        if not rf_available:
            # No usable RF capture (hardware not yet attached, burst not
            # detected, ...). LOW_ENERGY/ADAPTIVE fall back to protocol-only
            # authentication to save power on RF capture/inference; stricter
            # modes require a usable RF confirmation.
            if resolved_mode in (AuthenticationMode.LOW_ENERGY, AuthenticationMode.ADAPTIVE):
                reason = "accepted on protocol authentication alone (RF capture unavailable, low-energy fallback)"
                return FusedAuthenticationDecision(
                    accepted=True,
                    reason=reason,
                    mode=resolved_mode,
                    confidence_threshold_used=threshold,
                    protocol_auth_ok=True,
                    replay_ok=True,
                    energy_ok=True,
                    rf_match=None,
                    rf_confidence=None,
                )
            error = rf_result.error if rf_result is not None else "no RF capture attempted"
            return FusedAuthenticationDecision(
                accepted=False,
                reason=f"RF identification unavailable: {error}",
                mode=resolved_mode,
                confidence_threshold_used=threshold,
                protocol_auth_ok=True,
                replay_ok=True,
                energy_ok=True,
                rf_match=None,
                rf_confidence=None,
            )

        expected_class = self._config.node_mapping.node_id_to_rf_class.get(node_id)
        rf_match = (not self._config.require_rf_match) or (rf_result.predicted_node == expected_class)
        confidence_ok = rf_result.confidence >= threshold
        accepted = rf_match and confidence_ok

        if not rf_match:
            reason = (
                f"RF fingerprint mismatch: predicted '{rf_result.predicted_node}', "
                f"expected '{expected_class}' for node_id={node_id}"
            )
        elif not confidence_ok:
            reason = f"RF confidence {rf_result.confidence:.4f} below {resolved_mode.value} threshold {threshold:.4f}"
        else:
            reason = f"accepted: protocol ok, RF confidence {rf_result.confidence:.4f} >= {threshold:.4f}"

        return FusedAuthenticationDecision(
            accepted=accepted,
            reason=reason,
            mode=resolved_mode,
            confidence_threshold_used=threshold,
            protocol_auth_ok=True,
            replay_ok=True,
            energy_ok=True,
            rf_match=rf_match,
            rf_confidence=rf_result.confidence,
        )
