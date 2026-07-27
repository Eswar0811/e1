"""Core 24h simulation loop.

One simulated "network minute" (configurable via
``Sim24hConfig.resolution_s``) per step: every sensor node's energy store
harvests + self-discharges every step (a shared, deterministic solar
profile -- see :mod:`experiment4.sim24h.harvest_profile`); the round-robin
scheduled node for that step reads its own real battery voltage, the
unmodified :class:`experiment4.mode_selector.ModeSelector` picks FULL/
NORMAL/LIGHT from it, and one packet -- built and authenticated through the
*exact same*, unmodified Sender -> Gateway -> Fog pipeline
:mod:`experiment4.runner` already wires up -- is sent, its real
Experiment-2-measured energy debited from that node's store, and the full
outcome logged.

Round-robin (one packet per step, cycling ``node_ids``) is what makes the
default ``resolution_s=60`` produce exactly ``24*60=1440`` total packets, per
the brief's own arithmetic -- not 1440 packets *per node*.

Each logged row's ``HarvestedEnergy_uJ`` is the *network-wide* harvest for
that step (``per-node harvest x number of nodes``, since harvest is shared/
deterministic across nodes) -- a deliberate simplification so hourly/table
aggregation is a plain sum over one row per minute rather than needing a
separate per-node-per-step harvest log; see ``report.py``'s "Simulation
Assumptions" section, which states this explicitly.
"""

from __future__ import annotations

import random
import time
from pathlib import Path

import numpy as np

from energy_simulation.harvesting.models import create_harvester
from energy_simulation.storage.models import create_storage
from experiment4 import protocol
from experiment4.auth_engine import Experiment4AuthEngine
from experiment4.config import Experiment4Config
from experiment4.gateway import Gateway
from experiment4.mode_selector import ModeSelector
from experiment4.models import SenderTelemetry
from experiment4.runner import (
    _build_puf_key_store,
    _build_sender,
    _establish_full_session,
    _process_through_gateway,
    _provision_nodes,
    build_fog_processor,
)
from experiment4.runner import _maybe_tamper as apply_tampering
from experiment4.sim24h.attacks import AttackType, apply_forgery, draw_attack_type
from experiment4.sim24h.config import Sim24hConfig
from experiment4.sim24h.models import Sim24hPacketRecord
from experiment4.sim24h.node_state import NodeState
from experiment4.sim24h.packet_log import Sim24hResultsLogger
from fog.core.processor import PacketProcessor
from fog.protocol.enums import AuthResult

_SECONDS_PER_DAY = 86400.0


def _mode_key(mode: protocol.AuthMode, suffix: str) -> str:
    return f"{mode.name.lower()}_{suffix}"


def run_simulation(
    exp4_config: Experiment4Config,
    sim24h_config: Sim24hConfig,
    mode_timing_s: dict[str, float],
    mode_energy_uj: dict[str, float],
    *,
    results_path: Path | str,
    max_steps: int | None = None,
    force_mode: protocol.AuthMode | None = None,
) -> Path:
    """Runs the full (or, with ``max_steps``, a truncated) 24h simulation
    and writes ``results_path`` (one row per simulated minute). Returns
    ``results_path``.

    ``force_mode``, when set, bypasses ``ModeSelector.select()`` and uses
    ``force_mode`` for every packet instead -- modeling a device with no
    adaptive energy budget (it cannot shed load in response to battery
    state). ``ModeSelector`` itself is never modified; this only changes
    whether the driver consults it. Default ``None`` preserves the normal,
    fully adaptive behavior every other caller relies on.
    """
    resolution_s = sim24h_config.resolution_s
    total_steps = int(_SECONDS_PER_DAY) // resolution_s
    if max_steps is not None:
        total_steps = min(total_steps, max_steps)

    node_ids = exp4_config.run.node_ids
    seed = exp4_config.run.seed

    devices = _provision_nodes(exp4_config, node_ids)
    puf_key_store = _build_puf_key_store(devices)
    processor, exp4_engine = build_fog_processor(exp4_config, puf_key_store)
    gateway = Gateway(exp4_config.channel, seed=seed)
    mode_selector = ModeSelector(exp4_config.thresholds)

    harvester = create_harvester(sim24h_config.harvesting, rng=np.random.default_rng(seed))

    nodes: dict[int, NodeState] = {}
    for node_id, device in devices.items():
        storage = create_storage(sim24h_config.storage)
        sender = _build_sender(exp4_config, node_id, device)
        nodes[node_id] = NodeState(node_id=node_id, storage=storage, sender=sender)

    attack_rng = random.Random(seed + 555)
    tamper_rng = random.Random(seed + 999)
    attack_weights = sim24h_config.attack_weights.as_dict()

    results_path = Path(results_path)
    if results_path.exists():
        results_path.unlink()

    packet_id = 0
    with Sim24hResultsLogger(results_path) as logger:
        for step in range(total_steps):
            t_s = float(step * resolution_s)
            hour = (t_s / 3600.0) % 24.0
            harvest_sample = harvester.sample(t_s, float(resolution_s))

            for node in nodes.values():
                node.storage.absorb(harvest_sample.energy_j, float(resolution_s))
                node.storage.apply_leakage(float(resolution_s))
                node.cumulative_harvested_j += harvest_sample.energy_j

            active_node_id = node_ids[step % len(node_ids)]
            node = nodes[active_node_id]

            packet_id += 1
            record = _process_one_packet(
                packet_id=packet_id,
                t_s=t_s,
                hour=hour,
                node=node,
                gateway=gateway,
                processor=processor,
                exp4_engine=exp4_engine,
                mode_selector=mode_selector,
                mode_timing_s=mode_timing_s,
                mode_energy_uj=mode_energy_uj,
                network_harvested_uj_this_step=harvest_sample.energy_j * 1e6 * len(node_ids),
                attack_weights=attack_weights,
                attack_rng=attack_rng,
                tamper_rng=tamper_rng,
                force_mode=force_mode,
            )
            logger.log(record)

    return results_path


def _process_one_packet(
    *,
    packet_id: int,
    t_s: float,
    hour: float,
    node: NodeState,
    gateway: Gateway,
    processor: PacketProcessor,
    exp4_engine: Experiment4AuthEngine,
    mode_selector: ModeSelector,
    mode_timing_s: dict[str, float],
    mode_energy_uj: dict[str, float],
    network_harvested_uj_this_step: float,
    attack_weights: dict[str, float],
    attack_rng: random.Random,
    tamper_rng: random.Random,
    force_mode: protocol.AuthMode | None = None,
) -> Sim24hPacketRecord:
    voltage = node.storage.voltage_v
    mode = force_mode if force_mode is not None else mode_selector.select(voltage)

    if mode is protocol.AuthMode.FULL and not node.sender.has_full_session:
        _establish_full_session(node.sender, gateway, processor, exp4_engine, voltage)
        if not node.sender.has_full_session:
            # Session establishment didn't complete this minute (rejected/
            # dropped handshake) -- fall back to NORMAL for this packet
            # rather than raising; a real device would simply retry FULL
            # next time voltage still qualifies.
            mode = protocol.AuthMode.NORMAL

    duration_s = mode_timing_s[_mode_key(mode, "s")]
    energy_uj = mode_energy_uj[_mode_key(mode, "uj")]
    energy_j = energy_uj * 1e-6

    delivered = node.storage.deliver(energy_j)
    battery_remaining_j = node.storage.energy_j
    battery_remaining_pct = node.storage.soc * 100.0

    if not delivered:
        return Sim24hPacketRecord(
            packet_id=packet_id,
            timestamp=t_s,
            hour=hour,
            node_id=node.node_id,
            voltage_v=voltage,
            current_a=0.0,
            power_w=0.0,
            mode=mode.name,
            latency_ms=0.0,
            energy_uj=0.0,
            success=False,
            rssi=float("nan"),
            snr=float("nan"),
            reason="battery_brownout",
            attack_type=AttackType.NORMAL.value,
            harvested_energy_uj=network_harvested_uj_this_step,
            battery_remaining_j=battery_remaining_j,
            battery_remaining_pct=battery_remaining_pct,
        )

    node.cumulative_consumed_j += energy_j
    power_w = energy_j / duration_s if duration_s > 0 else 0.0
    current_a = power_w / voltage if voltage > 0 else 0.0
    telemetry = SenderTelemetry(voltage_v=voltage, current_a=current_a, power_w=power_w, mode=mode)

    attack_type = draw_attack_type(attack_rng, attack_weights)

    raw: bytes | None = None
    if attack_type is AttackType.REPLAY:
        raw = node.pick_replay_frame(attack_rng)
        if raw is None:
            attack_type = AttackType.NORMAL  # nothing to replay yet (start of day)

    if raw is None:
        packet = node.sender.build_data_packet(telemetry)
        if attack_type is AttackType.FORGERY:
            apply_forgery(packet, tamper_rng)
        elif attack_type is AttackType.TAMPERING:
            apply_tampering(packet, 1.0, tamper_rng)
        raw = packet.serialize()
        if attack_type is AttackType.NORMAL:
            node.record_sent_frame(raw)

    start = time.perf_counter()
    outcome, fog_packet = _process_through_gateway(raw, gateway, processor)
    latency_ms = (time.perf_counter() - start) * 1000.0

    if outcome is None:
        return Sim24hPacketRecord(
            packet_id=packet_id,
            timestamp=t_s,
            hour=hour,
            node_id=node.node_id,
            voltage_v=voltage,
            current_a=current_a,
            power_w=power_w,
            mode=mode.name,
            latency_ms=latency_ms,
            energy_uj=energy_uj,
            success=False,
            rssi=float("nan"),
            snr=float("nan"),
            reason="dropped_on_link",
            attack_type=attack_type.value,
            harvested_energy_uj=network_harvested_uj_this_step,
            battery_remaining_j=battery_remaining_j,
            battery_remaining_pct=battery_remaining_pct,
        )

    success = outcome.auth_result == AuthResult.AUTH_SUCCESS
    reason = _classify_reason(attack_type, outcome.auth_result, success, outcome.reason)

    result_packet = fog_packet if fog_packet is not None else None
    rssi = result_packet.rssi if result_packet is not None else float("nan")
    snr = result_packet.snr if result_packet is not None else float("nan")

    return Sim24hPacketRecord(
        packet_id=packet_id,
        timestamp=t_s,
        hour=hour,
        node_id=node.node_id,
        voltage_v=voltage,
        current_a=current_a,
        power_w=power_w,
        mode=mode.name,
        latency_ms=outcome.latency_ms if outcome.latency_ms is not None else latency_ms,
        energy_uj=energy_uj,
        success=success,
        rssi=rssi,
        snr=snr,
        reason=reason,
        attack_type=attack_type.value,
        harvested_energy_uj=network_harvested_uj_this_step,
        battery_remaining_j=battery_remaining_j,
        battery_remaining_pct=battery_remaining_pct,
    )


def _classify_reason(attack_type: AttackType, auth_result: AuthResult | None, success: bool, base_reason: str) -> str:
    # fog.auth.engine.AuthDecision.reason defaults to "" on a plain
    # AUTH_SUCCESS with nothing more to say; an empty CSV field round-trips
    # through pandas as NaN, which breaks Reason.str methods downstream
    # (experiment4.analysis_full._classify_packets, reused for the
    # confusion-matrix-adjacent tradeoff plots) -- keep it non-empty.
    base_reason = base_reason or "ok"
    if attack_type is AttackType.REPLAY:
        if auth_result == AuthResult.AUTH_REPLAY:
            return "replay (correctly rejected): " + base_reason
        if success:
            return "FALSE_ACCEPT: " + base_reason
        return base_reason
    if attack_type is AttackType.FORGERY:
        return ("FALSE_ACCEPT: " if success else "forged (correctly rejected): ") + base_reason
    if attack_type is AttackType.TAMPERING:
        return ("FALSE_ACCEPT: " if success else "tampered (correctly rejected): ") + base_reason
    return base_reason
