"""Phase H11 -- integration tests: the full fog protocol pipeline (unmodified
Phase A-C code) fused with the Phase H RF-authentication layer.

``test_live_receiver_accepts_matching_signed_packet`` exercises "replay
captured IQ" + "offline evaluation": it probes the real trained CNN once to
discover what it actually predicts for a synthetic burst, then builds a
packet claiming *that* predicted node -- proving the accept path is wired
correctly end to end without hardcoding the CNN's exact (training-quality
dependent) confidence number.

``test_live_receiver_simulation_mode_runs`` exercises "simulation mode" /
"live mode" against fog's own paced traffic generator (the same source the
``fog`` CLI drives in production), at a slow enough rate that packet
timestamps (1s resolution) don't collide with each other.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np

from authentication.config import (
    AuthenticationConfig,
    ConfidenceThresholdConfig,
    NodeMappingConfig,
    RFCaptureConfig,
    RFSourceType,
)
from fog.config.loader import FogConfig
from fog.config.schema import (
    AppConfig,
    AuthConfig,
    DatabaseConfig,
    LoggingConfig,
    SimulationConfig,
    SourceConfig,
    SourceType,
    TestbedConfig,
)
from fog.io.base import RawFrame
from fog.protocol.enums import ParserFormat
from rf_pipeline.io.base import IQRecording, IQSource
from tests.conftest import TEST_KEY, make_burst_iq, make_signed_packet, requires_checkpoint

SAMPLE_RATE = 2_000_000.0


class _OneShotIQSource(IQSource):
    """Serves the same fixed recording forever (enough for a handful of test packets)."""

    def __init__(self, samples: np.ndarray, sample_rate_hz: float = SAMPLE_RATE) -> None:
        super().__init__()
        self._samples = samples
        self._sample_rate_hz = sample_rate_hz

    def connect(self) -> None:
        self._connected = True

    def disconnect(self) -> None:
        self._connected = False

    def read(self) -> IQRecording | None:
        return IQRecording(samples=self._samples, sample_rate_hz=self._sample_rate_hz)


class _ListPacketSource:
    """Minimal fog.io.base.PacketSource: replays a fixed list of frames, then EOF."""

    def __init__(self, frames: list[RawFrame]) -> None:
        self._frames = list(frames)
        self._i = 0
        self._connected = False

    @property
    def is_connected(self) -> bool:
        return self._connected

    def connect(self) -> None:
        self._connected = True

    def disconnect(self) -> None:
        self._connected = False

    def receive(self, timeout: float | None = None) -> RawFrame | None:
        if self._i >= len(self._frames):
            return None
        frame = self._frames[self._i]
        self._i += 1
        return frame

    def send(self, data: bytes) -> None:
        return None


def _fog_config(tmp_path: Path, node_ids: list[int]) -> FogConfig:
    key_hex = TEST_KEY.hex()
    return FogConfig(
        app=AppConfig(source=SourceConfig(type=SourceType.SIMULATION)),
        simulation=SimulationConfig(
            seed=1,
            num_nodes=len(node_ids),
            node_id_start=min(node_ids),
            packet_rate_hz=1000.0,
            duration_s=None,
            jitter_ms=0.0,
        ),
        auth=AuthConfig(simulated_keys={nid: key_hex for nid in node_ids}, max_timestamp_drift_s=3600.0),
        database=DatabaseConfig(path=tmp_path / "fog.db", export_dir=tmp_path / "exports"),
        logging=LoggingConfig(
            console_enabled=False,
            file_enabled=False,
            json_enabled=False,
            csv_enabled=False,
            file_path=tmp_path / "logs" / "fog.log",
            json_path=tmp_path / "logs" / "fog.jsonl",
            csv_path=tmp_path / "logs" / "fog.csv",
        ),
        testbed=TestbedConfig(output_dir=tmp_path / "testbed_runs", db_path=tmp_path / "testbed.db"),
    )


@requires_checkpoint
def test_live_receiver_accepts_matching_signed_packet(tmp_path: Path, rf_model_config) -> None:
    from authentication.rf_authenticator import RFAuthenticator

    burst = make_burst_iq(seed=5)
    probe = RFAuthenticator(rf_model_config)
    probe_result = probe.identify_from_iq(burst, SAMPLE_RATE)
    assert probe_result.ok
    node_id_for_prediction = {"node1": 1, "node2": 2, "node3": 3}[probe_result.predicted_node]

    auth_config = AuthenticationConfig(
        model=rf_model_config,
        rf_capture=RFCaptureConfig(source_type=RFSourceType.SYNTHETIC),
        confidence_threshold=ConfidenceThresholdConfig(normal=0.01),
        node_mapping=NodeMappingConfig(node_id_to_rf_class={node_id_for_prediction: probe_result.predicted_node}),
        decisions_csv_path=str(tmp_path / "decisions.csv"),
    )

    packet = make_signed_packet(node_id=node_id_for_prediction, sequence_number=1)
    frame = RawFrame(data=packet.serialize(), format_hint=ParserFormat.BINARY)
    fog_config = _fog_config(tmp_path, [node_id_for_prediction])

    from receiver.live_receiver import LiveReceiver

    events = []
    receiver = LiveReceiver(fog_config, auth_config, on_decision=events.append)
    receiver._fog_stack.source = _ListPacketSource([frame])  # controlled single-packet source
    receiver._fog_stack.source.connect()
    receiver._iq_source = _OneShotIQSource(burst)
    receiver._iq_source.connect()

    processed = receiver.run()
    receiver.close()

    assert processed == 1
    assert len(events) == 1
    event = events[0]
    assert event.decision.accepted
    assert event.decision.rf_match is True
    assert event.rf_result.predicted_node == probe_result.predicted_node

    summary = receiver.statistics.summary()
    assert summary["total_packets"] == 1
    assert summary["accepted"] == 1


def test_live_receiver_rejects_protocol_auth_failure(tmp_path: Path, rf_model_config) -> None:
    auth_config = AuthenticationConfig(
        model=rf_model_config,
        rf_capture=RFCaptureConfig(source_type=RFSourceType.SYNTHETIC),
        decisions_csv_path=str(tmp_path / "decisions.csv"),
        always_run_rf_capture=False,
    )

    # Signed with the wrong key -> protocol authentication fails.
    packet = make_signed_packet(node_id=1, key=b"\x00" * 32, sequence_number=1)
    frame = RawFrame(data=packet.serialize(), format_hint=ParserFormat.BINARY)
    fog_config = _fog_config(tmp_path, [1])

    from receiver.live_receiver import LiveReceiver

    events = []
    receiver = LiveReceiver(fog_config, auth_config, on_decision=events.append)
    receiver._fog_stack.source = _ListPacketSource([frame])
    receiver._fog_stack.source.connect()

    processed = receiver.run()
    receiver.close()

    assert processed == 1
    assert len(events) == 1
    decision = events[0].decision
    assert not decision.accepted
    assert "protocol authentication failed" in decision.reason
    # RF capture must have been skipped: nothing to authenticate.
    assert events[0].rf_result is None


@requires_checkpoint
def test_live_receiver_rejects_rf_mismatch(tmp_path: Path, rf_model_config) -> None:
    burst = make_burst_iq(seed=5)
    auth_config = AuthenticationConfig(
        model=rf_model_config,
        rf_capture=RFCaptureConfig(source_type=RFSourceType.SYNTHETIC),
        node_mapping=NodeMappingConfig(node_id_to_rf_class={1: "__no_such_class__"}),
        decisions_csv_path=str(tmp_path / "decisions.csv"),
    )
    packet = make_signed_packet(node_id=1, sequence_number=1)
    frame = RawFrame(data=packet.serialize(), format_hint=ParserFormat.BINARY)
    fog_config = _fog_config(tmp_path, [1])

    from receiver.live_receiver import LiveReceiver

    events = []
    receiver = LiveReceiver(fog_config, auth_config, on_decision=events.append)
    receiver._fog_stack.source = _ListPacketSource([frame])
    receiver._fog_stack.source.connect()
    receiver._iq_source = _OneShotIQSource(burst)
    receiver._iq_source.connect()

    receiver.run()
    receiver.close()

    decision = events[0].decision
    assert not decision.accepted
    assert decision.rf_match is False


def test_live_receiver_simulation_mode_runs(tmp_path: Path, rf_model_config) -> None:
    """Plumbing/smoke test against fog's own paced simulator (Phase H11
    "simulation mode" / "live mode"): slow enough that distinct packets get
    distinct integer-second timestamps, so nothing here is a replay."""
    auth_config = AuthenticationConfig(
        model=rf_model_config,
        rf_capture=RFCaptureConfig(source_type=RFSourceType.SYNTHETIC),
        decisions_csv_path=str(tmp_path / "decisions.csv"),
    )
    fog_config = _fog_config(tmp_path, [1, 2])
    fog_config.simulation.packet_rate_hz = 2.0  # real pacing: ~0.5s apart

    from receiver.live_receiver import LiveReceiver

    events = []
    with LiveReceiver(fog_config, auth_config, on_decision=events.append) as receiver:
        processed = receiver.run(max_packets=3)
        assert processed == 3
        assert len(events) == 3
        summary = receiver.statistics.summary()
        assert summary["total_packets"] == 3
