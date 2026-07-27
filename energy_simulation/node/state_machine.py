"""Phase E4 -- node lifecycle state machine.

One :class:`Node` owns a storage device, a consumption model, a packet
scheduler, and an optimizer strategy, and advances one timestep at a time:

    BOOT -> INITIALIZE -> IDLE -> HARVEST -> SENSE -> AUTHENTICATE -> TRANSMIT
         -> SLEEP -> WAKE -> (repeat) ... -> SHUTDOWN (brown-out) -> BOOT (recover)

State transitions depend on available energy (SoC vs brown-out/recover
thresholds), the duty-cycle schedule (``sense_interval_s``), the authentication
policy / Lyapunov optimizer, and the harvested energy absorbed each step. Every
step emits one :class:`~energy_simulation.core.models.StepRecord`.

The node is deterministic given its RNG, so a fixed seed reproduces a run
exactly (Phase E7 reproducibility requirement).
"""

from __future__ import annotations

import numpy as np

from energy_simulation.config.loader import EnergyConfig
from energy_simulation.core.models import (
    HarvestSample,
    NodeResult,
    NodeState,
    PacketPriority,
    StepRecord,
)
from energy_simulation.node.consumption import ConsumptionModel
from energy_simulation.optimization.lyapunov import OptimizationStrategy, OptimizerState, create_optimizer
from energy_simulation.scheduler.scheduler import PacketScheduler
from energy_simulation.storage.models import StorageDevice, create_storage

_RECHARGE_HYSTERESIS = 0.05  # SoC swing needed to count one recharge cycle


class Node:
    """A single energy-harvesting IoT node running the adaptive auth protocol."""

    def __init__(self, node_id: int, config: EnergyConfig, seed: int | None = None) -> None:
        self.node_id = node_id
        self.config = config
        self._rng = np.random.default_rng(seed if seed is not None else config.simulation.seed + node_id)

        self.storage: StorageDevice = create_storage(config.battery)
        self.consumption = ConsumptionModel(config.simulation.operations)
        self.scheduler = PacketScheduler(node_id, config.simulation.traffic, self._rng)
        self.optimizer: OptimizationStrategy = create_optimizer(config.authentication)
        self.opt_state = OptimizerState()

        self.state = NodeState.BOOT
        self.result = NodeResult(node_id=node_id)

        self._next_sense_s = 0.0
        self._sleep_until_s = 0.0
        self._alive_time_s = 0.0
        self._prev_soc = self.storage.soc
        self._recharge_low = self.storage.soc
        self._booted = False

    # ---------------------------------------------------------------- helpers
    @property
    def _node_cfg(self):  # noqa: ANN202 - internal shorthand
        return self.config.simulation.node

    def _draw_from_storage(self, energy_j: float) -> bool:
        """Attempt to spend ``energy_j``; on success add to the consumed total."""
        if self.storage.deliver(energy_j):
            self.result.total_consumed_j += energy_j
            return True
        return False

    def _track_recharge(self, soc: float) -> None:
        # Count a recharge cycle each time SoC climbs a hysteresis band up from
        # a recent low -- a proxy for supercap/battery charge cycles.
        if soc < self._recharge_low:
            self._recharge_low = soc
        elif soc - self._recharge_low >= _RECHARGE_HYSTERESIS:
            self.result.recharge_cycles += 1
            self._recharge_low = soc

    # ----------------------------------------------------------------- attack
    def _apply_energy_denial(self, t_s: float, dt_s: float) -> None:
        cfg = self.config.simulation.energy_denial
        if not cfg.enabled or not (cfg.start_s <= t_s < cfg.start_s + cfg.duration_s):
            return
        forced = cfg.forced_rx_per_s * dt_s
        whole = int(forced) + (1 if self._rng.random() < (forced - int(forced)) else 0)
        for _ in range(whole):
            if not self._draw_from_storage(self.consumption.receive_j()):
                break

    # -------------------------------------------------------- sense/auth/tx
    def _service_queue(self, t_s: float, harvest_w: float) -> tuple[bool, str | None, bool]:
        """Authenticate + transmit as many queued packets as energy allows.

        Returns (any_transmitted, last_auth_level, any_auth_success).
        """
        transmitted = False
        auth_success = False
        last_level: str | None = None
        # Bounded by current queue depth so one wake can't loop unboundedly.
        for _ in range(len(self.scheduler)):
            packet = self.scheduler.peek()
            if packet is None:
                break
            is_critical = packet.priority is PacketPriority.HIGH
            decision = self.optimizer.decide(
                self.opt_state,
                self.storage.soc,
                harvest_w,
                packet.priority,
                has_packet=True,
                packet_is_critical=is_critical,
            )
            last_level = decision.auth_level.value
            if not decision.transmit:
                self.scheduler.postpone(packet)
                break

            spec = self.config.authentication.levels[decision.auth_level]
            self.result.auth_attempts += 1
            if not self._draw_from_storage(self.consumption.authenticate_j(spec)):
                break  # brown-out mid-auth: leave packet queued
            auth_success = True
            self.result.auth_successes += 1
            if not self._draw_from_storage(self.consumption.transmit_j()):
                break  # authenticated but could not transmit
            packet.auth_level = decision.auth_level
            packet.transmitted_s = t_s
            self.scheduler.pop(packet)
            self.result.delivered_packets.append(packet)
            self.result.packets_delivered += 1
            transmitted = True
        return transmitted, last_level, auth_success

    # ------------------------------------------------------------------- step
    def step(self, sample: HarvestSample, t_s: float, dt_s: float) -> StepRecord:
        """Advance the node by one timestep and return its telemetry row."""
        # 1) Energy in/out that always happens: harvest, leakage, attack drain.
        harvested = self.storage.absorb(sample.energy_j, dt_s)
        self.result.total_harvested_j += harvested
        self.storage.apply_leakage(dt_s)
        self._apply_energy_denial(t_s, dt_s)

        # 2) Optimizer virtual-queue bookkeeping (Phase E6).
        self.optimizer.update_queue(self.opt_state, self.storage.soc)

        soc = self.storage.soc
        self._track_recharge(soc)
        transmitted = False
        auth_success = False
        auth_level: str | None = None

        # 3) Brown-out / recovery gating.
        if self.state is NodeState.SHUTDOWN:
            if soc >= self._node_cfg.recover_soc:
                self.state = NodeState.BOOT
            else:
                return self._record(NodeState.SHUTDOWN, sample, dt_s, None, False, False)

        if soc <= self._node_cfg.brownout_soc:
            if self.state is not NodeState.SHUTDOWN:
                self.result.brownouts += 1
            self.state = NodeState.SHUTDOWN
            self.consumption.state_dwell_j(NodeState.SLEEP, dt_s)  # residual sleep draw
            return self._record(NodeState.SHUTDOWN, sample, dt_s, None, False, False)

        # 4) One-time boot on first alive step (or after recovery).
        if self.state is NodeState.BOOT:
            self._draw_from_storage(self.consumption.boot_j(self._node_cfg.boot_energy_j))
            self.state = NodeState.INITIALIZE
            self._next_sense_s = t_s
        self._alive_time_s += dt_s

        # 5) Duty cycle: sense at scheduled times, otherwise sleep.
        if t_s >= self._next_sense_s:
            self.consumption.sense_j()
            self.scheduler.generate(t_s)
            transmitted, auth_level, auth_success = self._service_queue(t_s, sample.power_w)
            active_state = NodeState.TRANSMIT if transmitted else NodeState.SENSE
            self._next_sense_s = t_s + self._node_cfg.sense_interval_s
        else:
            self.consumption.state_dwell_j(NodeState.SLEEP, dt_s)
            active_state = NodeState.SLEEP

        self.state = active_state
        return self._record(active_state, sample, dt_s, auth_level, transmitted, auth_success)

    def _record(
        self,
        state: NodeState,
        sample: HarvestSample,
        dt_s: float,
        auth_level: str | None,
        transmitted: bool,
        auth_success: bool,
    ) -> StepRecord:
        from energy_simulation.config.schema import AuthLevel

        record = StepRecord(
            t_s=sample.t_s,
            node_id=self.node_id,
            state=state,
            irradiance_w_m2=sample.irradiance_w_m2,
            harvested_power_w=sample.power_w,
            harvested_energy_j=sample.energy_j,
            consumed_energy_j=self.consumption.ledger.total(),
            stored_energy_j=self.storage.energy_j,
            soc=self.storage.soc,
            voltage_v=self.storage.voltage_v,
            auth_level=AuthLevel(auth_level) if auth_level else None,
            transmitted=transmitted,
            auth_success=auth_success,
            packets_queued=len(self.scheduler),
            lyapunov_queue=self.opt_state.queue,
            lyapunov_drift=self.opt_state.last_drift,
        )
        self.result.records.append(record)
        self.result.packets_created = self.scheduler.created_count
        return record

    def finalize(self) -> NodeResult:
        """Populate terminal summary fields after the run."""
        self.result.lifetime_s = self._alive_time_s
        return self.result
