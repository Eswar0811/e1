"""Phase H3 -- live receiver.

    Incoming LoRa Packet -> Packet Parsing -> Device ID Verification
        -> RF IQ Capture (RTL-SDR) -> Packet Extraction -> Spectrogram
        -> CNN Inference -> RF Confidence (Cphi) -> Energy Context
        -> Authentication Decision -> CSV Logging

The protocol-layer half of that diagram (parsing, device-ID/HMAC
verification, protocol-level replay protection) is *entirely* unmodified
Phase A-C code: :func:`fog.core.bootstrap.build_stack` builds the exact same
:class:`fog.core.processor.PacketProcessor` the ``fog`` CLI uses. This module
adds the RF-fingerprint half by hooking that processor's ``on_event``
callback -- the extension point it was already designed with -- rather than
reimplementing packet reception, parsing, or protocol authentication.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from authentication.authentication_engine import AuthenticationEngine, FusedAuthenticationDecision
from authentication.config import AuthenticationConfig, load_authentication_config
from authentication.decision_logger import DecisionLogger
from authentication.energy_monitor import EnergyMonitor, EnergyReading, create_energy_monitor
from authentication.replay_detector import ReplayDetector
from authentication.rf_authenticator import RFAuthenticator, RFIdentificationResult, create_iq_source
from authentication.statistics import AuthenticationStatistics
from fog.config.loader import FogConfig, load_full_config
from fog.core.bootstrap import FogStack, build_stack
from fog.core.processor import ProcessingOutcome
from rf_pipeline.io.base import IQSource


@dataclass(slots=True)
class LiveDecisionEvent:
    """Everything produced for one received packet -- the payload handed to
    ``on_decision`` callbacks (dashboards, tests, ...)."""

    outcome: ProcessingOutcome
    rf_result: RFIdentificationResult | None
    energy_reading: EnergyReading | None
    decision: FusedAuthenticationDecision
    total_latency_ms: float


DecisionCallback = Callable[[LiveDecisionEvent], None]


class LiveReceiver:
    """Drives ``fog``'s packet pipeline and fuses each outcome with RF
    fingerprint identification + live energy context into one decision."""

    def __init__(
        self,
        fog_config: FogConfig,
        auth_config: AuthenticationConfig,
        on_decision: DecisionCallback | None = None,
        seed: int = 42,
    ) -> None:
        self._auth_config = auth_config
        self._on_decision = on_decision
        self._packet_count = 0

        self._rf_authenticator = RFAuthenticator(
            auth_config.model, auth_config.burst_detection, auth_config.spectrogram
        )
        self._iq_source: IQSource = create_iq_source(auth_config.rf_capture, seed=seed)
        self._iq_source.connect()

        self._energy_monitor: EnergyMonitor = create_energy_monitor(auth_config.energy)
        self._energy_monitor.connect()

        self._auth_engine = AuthenticationEngine(auth_config)
        self._replay_detector = ReplayDetector(auth_config.replay)
        self._decision_logger = DecisionLogger(auth_config.decisions_csv_path)

        self._fog_stack: FogStack = build_stack(fog_config, on_event=self._on_fog_event)

    @classmethod
    def from_config_paths(
        cls,
        fog_config_path: Path | str | None = None,
        auth_config_path: Path | str | None = None,
        on_decision: DecisionCallback | None = None,
        seed: int = 42,
    ) -> LiveReceiver:
        fog_config = load_full_config(Path(fog_config_path) if fog_config_path else None)
        auth_config = load_authentication_config(auth_config_path)
        return cls(fog_config, auth_config, on_decision=on_decision, seed=seed)

    def _should_capture_rf(self, protocol_ok: bool) -> bool:
        return self._auth_config.always_run_rf_capture or protocol_ok

    def _on_fog_event(self, outcome: ProcessingOutcome) -> None:
        """Registered as the fog ``PacketProcessor``'s ``on_event`` callback --
        runs once per frame, after protocol parsing/auth/replay/ack/DB/logging
        have already happened unmodified."""
        packet = outcome.packet
        if packet is None:
            return  # unparseable frame: fog already logged it, nothing to authenticate

        protocol_ok = outcome.accepted
        replay_outcome = self._replay_detector.check(packet)

        rf_result: RFIdentificationResult | None = None
        if self._should_capture_rf(protocol_ok):
            rf_result = self._rf_authenticator.identify_from_source(self._iq_source)

        energy_reading = self._energy_monitor.read()

        t_fusion0 = time.perf_counter()
        decision = self._auth_engine.decide(
            node_id=packet.node_id,
            protocol_auth_ok=protocol_ok,
            protocol_reason=outcome.reason,
            rf_result=rf_result,
            energy_reading=energy_reading,
            replay_ok=replay_outcome.ok,
            replay_reason=replay_outcome.reason,
        )
        authentication_latency_ms = (time.perf_counter() - t_fusion0) * 1000

        rf_latency_total = rf_result.total_latency_ms if rf_result is not None else 0.0
        total_latency_ms = (outcome.latency_ms or 0.0) + rf_latency_total + authentication_latency_ms

        self._packet_count += 1
        self._decision_logger.log(
            packet_number=packet.sequence_number,
            device_id=packet.node_id,
            predicted_node=rf_result.predicted_node if rf_result is not None else None,
            confidence=rf_result.confidence if (rf_result is not None and rf_result.ok) else None,
            authentication_mode=decision.mode.value,
            voltage_v=energy_reading.voltage_v,
            current_a=energy_reading.current_a,
            power_w=energy_reading.power_w,
            authentication_result=decision.result_label,
            latency_ms=total_latency_ms,
            reason=decision.reason,
            capture_latency_ms=rf_result.capture_latency_ms if rf_result is not None else 0.0,
            preprocessing_latency_ms=rf_result.preprocessing_latency_ms if rf_result is not None else 0.0,
            inference_latency_ms=rf_result.inference_latency_ms if rf_result is not None else 0.0,
            authentication_latency_ms=authentication_latency_ms,
            ground_truth_attack=packet.metadata.ground_truth_attack,
        )

        if self._on_decision is not None:
            self._on_decision(
                LiveDecisionEvent(
                    outcome=outcome,
                    rf_result=rf_result,
                    energy_reading=energy_reading,
                    decision=decision,
                    total_latency_ms=total_latency_ms,
                )
            )

    def run(self, max_packets: int | None = None) -> int:
        """Drain the configured fog source until exhausted (or ``max_packets`` is hit)."""
        return self._fog_stack.processor.run(self._fog_stack.source, max_packets=max_packets)

    @property
    def packet_count(self) -> int:
        return self._packet_count

    @property
    def statistics(self) -> AuthenticationStatistics:
        return AuthenticationStatistics(self._decision_logger.path)

    def close(self) -> None:
        self._fog_stack.close()
        self._iq_source.disconnect()
        self._energy_monitor.disconnect()
        self._decision_logger.close()

    def __enter__(self) -> LiveReceiver:
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()
