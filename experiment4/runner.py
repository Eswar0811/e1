"""Orchestrates one Experiment 4 run: Sender -> Gateway -> Fog -> Gateway ->
Sender, ``packets_per_mode`` packets per mode per node, logging every
outcome to ``experiment4_results.csv``.

Wires together, unmodified: :class:`fog.auth.engine.AuthEngine` (structural
checks only, composed by :class:`experiment4.auth_engine.Experiment4AuthEngine`),
:class:`fog.replay.protection.ReplayProtector`, :class:`fog.database.repository.PacketRepository`,
:class:`fog.protocol.ack.AckGenerator`, and :class:`fog.core.processor.PacketProcessor`
-- the only new piece of the fog-side pipeline is ``Experiment4AuthEngine`` itself.
"""

from __future__ import annotations

import random
import time
from collections import deque
from pathlib import Path

from experiment4 import protocol
from experiment4.auth_engine import Experiment4AuthEngine
from experiment4.config import Experiment4Config
from experiment4.crypto import puf
from experiment4.decision_logger import ResultsLogger
from experiment4.gateway import Gateway
from experiment4.mode_selector import ModeSelector
from experiment4.models import PacketOutcome, SenderTelemetry
from experiment4.sender_sim import SimulatedSender
from fog.auth.engine import AuthEngine
from fog.auth.keystore import KeyStore, SimulatedKeyProvider
from fog.config.schema import AuthConfig, DatabaseConfig
from fog.core.processor import PacketProcessor, ProcessingOutcome
from fog.database.repository import PacketRepository
from fog.io.base import RawFrame
from fog.protocol.ack import AckGenerator
from fog.protocol.enums import AuthResult, ParserFormat
from fog.protocol.packet import Packet
from fog.replay.protection import ReplayProtector

FOG_NODE_ID = 0


def _build_puf_key_store(nodes: dict[int, puf.ProvisionedDevice]) -> KeyStore:
    simulated_keys = {node_id: device.device_key.key_bytes.hex() for node_id, device in nodes.items()}
    return KeyStore(SimulatedKeyProvider(simulated_keys))


def _provision_nodes(config: Experiment4Config, node_ids: list[int]) -> dict[int, puf.ProvisionedDevice]:
    ecc = puf.build_ecc(config.puf.ecc.repetition_factor, config.puf.ecc.secret_length_bits)
    devices: dict[int, puf.ProvisionedDevice] = {}
    for node_id in node_ids:
        synthetic = config.puf.synthetic.model_copy(update={"seed": config.puf.synthetic.seed + node_id})
        devices[node_id] = puf.provision_device(
            node_id,
            synthetic_config=synthetic,
            enrollment_config=config.puf.enrollment,
            ecc=ecc,
            crypto_config=config.puf.crypto,
            rng_seed=config.puf.provisioning_seed + node_id,
        )
    return devices


def _build_sender(config: Experiment4Config, node_id: int, device: puf.ProvisionedDevice) -> SimulatedSender:
    ecc = puf.build_ecc(config.puf.ecc.repetition_factor, config.puf.ecc.secret_length_bits)
    energy_bands = {
        "full": config.energy.full,
        "normal": config.energy.normal,
        "light": config.energy.light,
    }
    return SimulatedSender(
        node_id=node_id,
        device=device,
        ecc=ecc,
        crypto_config=config.puf.crypto,
        ecdh_config=config.ecdh,
        energy_bands=energy_bands,
        thresholds_selector=ModeSelector(config.thresholds),
        boot_index_start=10_000 * node_id,
        seed=config.run.seed + node_id,
    )


def build_fog_processor(config: Experiment4Config, puf_key_store: KeyStore) -> tuple[PacketProcessor, Experiment4AuthEngine]:
    auth_config = AuthConfig(max_timestamp_drift_s=3600.0)
    base_engine = AuthEngine(auth_config, KeyStore(SimulatedKeyProvider({})))
    exp4_engine = Experiment4AuthEngine(
        base=base_engine,
        puf_key_store=puf_key_store,
        ecdh_config=config.ecdh,
        fog_node_id=FOG_NODE_ID,
    )
    replay_protector = ReplayProtector(auth_config.replay)
    repository = PacketRepository(DatabaseConfig(path=Path(":memory:")))
    repository.connect()
    ack_generator = AckGenerator(fog_node_id=FOG_NODE_ID)
    processor = PacketProcessor(
        auth_engine=exp4_engine,  # duck-typed: implements .authenticate(packet, now) -> AuthDecision
        replay_protector=replay_protector,
        repository=repository,
        ack_generator=ack_generator,
    )
    return processor, exp4_engine


def _process_through_gateway(
    packet_bytes: bytes, gateway: Gateway, processor: PacketProcessor
) -> tuple[ProcessingOutcome | None, Packet | None]:
    forward = gateway.forward(packet_bytes)
    if forward.dropped or forward.packet is None:
        return None, None

    frame = RawFrame(data=forward.packet.serialize(), format_hint=ParserFormat.BINARY)
    outcome = processor.process_frame(frame)
    return outcome, outcome.packet


def run_experiment(config: Experiment4Config, *, results_path: Path | str | None = None) -> Path:
    """Runs ``config.run.packets_per_mode`` packets per mode per node
    through Sender -> Gateway -> Fog -> Gateway -> Sender, writing
    ``experiment4_results.csv``. Returns the CSV path.
    """
    out_dir = Path(config.output.csv_directory)
    if not out_dir.is_absolute():
        from experiment4.config import PROJECT_ROOT

        out_dir = PROJECT_ROOT / out_dir
    results_csv = Path(results_path) if results_path is not None else out_dir / config.output.results_filename
    if results_csv.exists():
        results_csv.unlink()

    devices = _provision_nodes(config, config.run.node_ids)
    puf_key_store = _build_puf_key_store(devices)
    processor, exp4_engine = build_fog_processor(config, puf_key_store)
    gateway = Gateway(config.channel, seed=config.run.seed)
    tamper_rng = random.Random(config.run.seed + 999)
    replay_rng = random.Random(config.run.seed + 1999)

    logger = ResultsLogger(results_csv)
    try:
        for node_id, device in devices.items():
            sender = _build_sender(config, node_id, device)
            sent_frames: deque[bytes] = deque(maxlen=32)
            for band_name in ("full", "normal", "light"):
                _run_mode_block(
                    node_id=node_id,
                    band_name=band_name,
                    sender=sender,
                    gateway=gateway,
                    processor=processor,
                    exp4_engine=exp4_engine,
                    config=config,
                    tamper_rng=tamper_rng,
                    replay_rng=replay_rng,
                    sent_frames=sent_frames,
                    logger=logger,
                )
    finally:
        logger.close()

    return results_csv


def _duration_s(mode: protocol.AuthMode, config: Experiment4Config) -> float:
    return {
        protocol.AuthMode.FULL: config.timing.full_s,
        protocol.AuthMode.NORMAL: config.timing.normal_s,
        protocol.AuthMode.LIGHT: config.timing.light_s,
    }[mode]


def _maybe_tamper(packet: Packet, probability: float, rng: random.Random) -> bool:
    """Corrupt one byte of ``packet.payload`` (the telemetry ciphertext for
    FULL/NORMAL, plaintext for LIGHT) *before* serialization, modeling an
    attacker/channel corruption in flight -- used only to measure
    false-acceptance/rejection rates in ``experiment4/analysis.py``.

    Deliberately does not touch ``auth_tag``/``crc`` directly: both get
    recomputed downstream (the gateway always refreshes ``crc`` for its own
    hop, see :meth:`experiment4.gateway.Gateway.forward`), so tampering
    them directly would just get silently overwritten rather than exercised.
    Corrupting ``payload`` is what a real bit error or forged plaintext
    would do, and is exactly what an AEAD tag is supposed to catch.
    """
    if rng.random() >= probability or not packet.payload:
        return False
    data = bytearray(packet.payload)
    idx = rng.randrange(len(data))
    data[idx] ^= 0xFF
    packet.payload = bytes(data)
    return True


def _maybe_replay(sent_frames: deque[bytes], probability: float, rng: random.Random) -> bytes | None:
    """With probability ``probability``, return a previously-sent raw frame
    verbatim (same sequence number/nonce/tag/payload/device ID -- nothing
    modified) instead of building a new packet, exercising
    :class:`fog.replay.protection.ReplayProtector` for real. Returns
    ``None`` if no replay is chosen (or no prior frame exists yet, e.g. the
    first few packets of a run) -- callers build a fresh packet in that case.
    """
    if rng.random() >= probability or not sent_frames:
        return None
    return rng.choice(sent_frames)


def _run_mode_block(
    *,
    node_id: int,
    band_name: str,
    sender: SimulatedSender,
    gateway: Gateway,
    processor: PacketProcessor,
    exp4_engine: Experiment4AuthEngine,
    config: Experiment4Config,
    tamper_rng: random.Random,
    replay_rng: random.Random,
    sent_frames: deque[bytes],
    logger: ResultsLogger,
) -> None:
    delivered = 0
    attempts = 0
    max_attempts = config.run.packets_per_mode * 20
    while delivered < config.run.packets_per_mode and attempts < max_attempts:
        attempts += 1
        telemetry = sender.read_telemetry(band_name)

        if telemetry.mode is protocol.AuthMode.FULL and not sender.has_full_session:
            _establish_full_session(sender, gateway, processor, exp4_engine, telemetry.voltage_v)
            if not sender.has_full_session:
                continue  # PUF-authenticated key exchange was rejected/dropped; retry next reading

        replayed_raw = _maybe_replay(sent_frames, config.channel.replay_probability, replay_rng)
        if replayed_raw is not None:
            # A genuine replay: resend identical bytes, no tampering applied
            # (the brief's Step 2 -- "without modifying any field").
            tampered = False
            replayed = True
            raw = replayed_raw
            packet = None
        else:
            packet = sender.build_data_packet(telemetry)
            tampered = _maybe_tamper(packet, config.channel.forged_tag_probability, tamper_rng)
            replayed = False
            raw = packet.serialize()
            if not tampered:
                sent_frames.append(raw)

        start = time.perf_counter()
        outcome, fog_packet = _process_through_gateway(raw, gateway, processor)
        latency_ms = (time.perf_counter() - start) * 1000.0

        if outcome is None:
            # Dropped on the (simulated) radio link before reaching the fog --
            # still logged (Success=0) so packet_delivery_ratio in
            # experiment4/analysis.py reflects transmission loss, not just
            # authentication outcome; not counted toward packets_per_mode,
            # matching a real sender that would simply retry.
            logger.log(
                PacketOutcome(
                    timestamp=time.time(),
                    node_id=node_id,
                    voltage_v=telemetry.voltage_v,
                    current_a=telemetry.current_a,
                    power_w=telemetry.power_w,
                    mode=telemetry.mode,
                    latency_ms=latency_ms,
                    energy_uj=telemetry.power_w * _duration_s(telemetry.mode, config) * 1e6,
                    success=False,
                    rssi=float("nan"),
                    snr=float("nan"),
                    reason="dropped_on_link",
                )
            )
            continue

        success = outcome.auth_result == AuthResult.AUTH_SUCCESS
        if replayed and success:
            reason = "FALSE_ACCEPT: " + (outcome.reason or "")
        elif replayed:
            # Deliberately contains "replay" so experiment4.analysis_full's
            # existing _classify_packets() (unmodified) buckets this
            # correctly -- see that function's Reason.str.contains regex.
            reason = "replay (correctly rejected): " + outcome.reason
        elif tampered and success:
            # A forged/corrupted packet was nonetheless accepted -- log it distinctly.
            reason = "FALSE_ACCEPT: " + (outcome.reason or "")
        elif tampered:
            reason = "forged (correctly rejected): " + outcome.reason
        else:
            reason = outcome.reason

        # _process_through_gateway() only returns a non-None outcome when the
        # gateway successfully forwarded and the fog successfully parsed the
        # frame, so fog_packet is always set here (never falls back to the
        # locally-built packet, which is None for a replayed frame anyway).
        assert fog_packet is not None
        result_packet = fog_packet
        logger.log(
            PacketOutcome(
                timestamp=time.time(),
                node_id=node_id,
                voltage_v=telemetry.voltage_v,
                current_a=telemetry.current_a,
                power_w=telemetry.power_w,
                mode=telemetry.mode,
                latency_ms=outcome.latency_ms if outcome.latency_ms is not None else latency_ms,
                energy_uj=telemetry.power_w * _duration_s(telemetry.mode, config) * 1e6,
                success=success,
                rssi=result_packet.rssi,
                snr=result_packet.snr,
                reason=reason,
            )
        )
        delivered += 1


def _establish_full_session(
    sender: SimulatedSender,
    gateway: Gateway,
    processor: PacketProcessor,
    exp4_engine: Experiment4AuthEngine,
    voltage_v: float,
) -> None:
    handshake_telemetry = SenderTelemetry(voltage_v=voltage_v, current_a=0.0, power_w=0.0, mode=protocol.AuthMode.FULL)
    key_exchange_packet = sender.build_key_exchange_packet(handshake_telemetry)
    outcome, _ = _process_through_gateway(key_exchange_packet.serialize(), gateway, processor)
    if outcome is None or outcome.auth_result != AuthResult.AUTH_SUCCESS:
        return
    reply = exp4_engine.pop_pending_reply(sender.node_id)
    if reply is None:
        return
    forward = gateway.forward(reply.serialize())
    if forward.packet is not None:
        sender.complete_key_exchange(forward.packet)
