"""Phase E6 -- Lyapunov drift-plus-penalty decision engine (pluggable).

Every strategy implements the :class:`OptimizationStrategy` interface so future
algorithms can be dropped in and compared without touching the simulator.

The Lyapunov strategy maintains a *virtual energy-deficit queue*

    Q(t)  =  max(0, energy_target - soc)          (backlog grows as energy drains)

and, each opportunity, chooses the control action (which authentication tier,
transmit or not) that minimizes the drift-plus-penalty bound

    Q(t) * energy_cost(action)  -  V * security_value(action)

Minimizing the first term keeps stored energy stable (avoids depletion);
maximizing the second term (weighted by V) maximizes authentication quality.
Large V favors security; small V favors survival. The strategy therefore
back-offs authentication strength exactly when the reserve is low, which is
the behavior the paper's adaptive policy claims.

Reported metrics -- Lyapunov drift, virtual-queue backlog, control decision,
and the running average energy reserve -- feed the analytics/plots.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from energy_simulation.authentication.policy import AdaptiveAuthPolicy
from energy_simulation.config.schema import AuthenticationConfig, AuthLevel, LyapunovConfig, OptimizerStrategy
from energy_simulation.core.models import PacketPriority


@dataclass(slots=True)
class OptimizerState:
    """Mutable per-node optimizer state (the virtual queue and last drift)."""

    queue: float = 0.0
    last_drift: float = 0.0
    reserve_sum: float = 0.0
    steps: int = 0

    @property
    def average_reserve(self) -> float:
        return self.reserve_sum / self.steps if self.steps else 0.0


@dataclass(slots=True)
class ControlDecision:
    transmit: bool
    auth_level: AuthLevel
    drift: float
    queue: float
    reason: str


@dataclass(slots=True)
class _Candidate:
    transmit: bool
    level: AuthLevel | None
    energy_cost_j: float
    security_value: float


class OptimizationStrategy(Protocol):
    """Pluggable decision strategy interface (Phase E6)."""

    def update_queue(self, state: OptimizerState, soc: float) -> None: ...

    def decide(
        self,
        state: OptimizerState,
        soc: float,
        harvest_power_w: float,
        priority: PacketPriority,
        has_packet: bool,
        packet_is_critical: bool,
    ) -> ControlDecision: ...


class LyapunovStrategy:
    """Drift-plus-penalty controller over the authentication-tier action set."""

    def __init__(self, auth: AuthenticationConfig, config: LyapunovConfig) -> None:
        self.auth = auth
        self.config = config
        self._policy = AdaptiveAuthPolicy(auth.policy)

    def update_queue(self, state: OptimizerState, soc: float) -> None:
        # Virtual backlog grows as SoC falls below the target reserve.
        deficit = self.config.energy_target_soc - soc
        state.queue = max(0.0, state.queue + self.config.queue_weight * deficit)
        state.reserve_sum += soc
        state.steps += 1

    def _candidates(self, has_packet: bool, floor: AuthLevel) -> list[_Candidate]:
        cands: list[_Candidate] = [_Candidate(transmit=False, level=None, energy_cost_j=0.0, security_value=0.0)]
        if has_packet:
            for level, spec in self.auth.levels.items():
                # Respect the priority floor: don't offer tiers weaker than it.
                if spec.security_weight < self.auth.levels[floor].security_weight:
                    continue
                cands.append(
                    _Candidate(
                        transmit=True,
                        level=level,
                        energy_cost_j=spec.energy_j,
                        security_value=spec.security_weight,
                    )
                )
        return cands

    def decide(
        self,
        state: OptimizerState,
        soc: float,
        harvest_power_w: float,
        priority: PacketPriority,
        has_packet: bool,
        packet_is_critical: bool,
    ) -> ControlDecision:
        floor = self._policy.priority_floor(priority)
        best: _Candidate | None = None
        best_cost = float("inf")
        for cand in self._candidates(has_packet, floor):
            # drift-plus-penalty: minimize Q*energy - V*security.
            objective = state.queue * cand.energy_cost_j - self.config.v_parameter * cand.security_value
            if objective < best_cost:
                best_cost, best = objective, cand

        assert best is not None
        # A critical/high packet must go out even under backlog pressure.
        if has_packet and not best.transmit and (packet_is_critical or priority is PacketPriority.HIGH):
            forced = max(self.auth.levels.items(), key=lambda kv: kv[1].security_weight)
            best = _Candidate(True, forced[0], forced[1].energy_j, forced[1].security_weight)

        level = best.level if best.level is not None else floor
        drift = 0.5 * state.queue * state.queue
        state.last_drift = drift
        return ControlDecision(
            transmit=best.transmit,
            auth_level=level,
            drift=drift,
            queue=state.queue,
            reason=f"Q={state.queue:.3f} V={self.config.v_parameter} obj={best_cost:.4f}->{level.value}",
        )


class GreedyStrategy:
    """Baseline: always authenticate at the strongest tier the SoC-threshold
    policy allows, ignoring the virtual queue. Useful as an ablation."""

    def __init__(self, auth: AuthenticationConfig, config: LyapunovConfig) -> None:
        self.auth = auth
        self.config = config
        self._policy = AdaptiveAuthPolicy(auth.policy)

    def update_queue(self, state: OptimizerState, soc: float) -> None:
        state.reserve_sum += soc
        state.steps += 1

    def decide(
        self,
        state: OptimizerState,
        soc: float,
        harvest_power_w: float,
        priority: PacketPriority,
        has_packet: bool,
        packet_is_critical: bool,
    ) -> ControlDecision:
        decision = self._policy.decide(soc, harvest_power_w, priority, packet_is_critical)
        return ControlDecision(
            transmit=has_packet and decision.transmit,
            auth_level=decision.auth_level,
            drift=0.0,
            queue=0.0,
            reason="greedy|" + decision.reason,
        )


class ThresholdStrategy:
    """Baseline: transmit only above a fixed SoC threshold, at the SoC-selected
    tier. The simplest energy-aware controller."""

    def __init__(self, auth: AuthenticationConfig, config: LyapunovConfig) -> None:
        self.auth = auth
        self.config = config
        self._policy = AdaptiveAuthPolicy(auth.policy)

    def update_queue(self, state: OptimizerState, soc: float) -> None:
        state.reserve_sum += soc
        state.steps += 1

    def decide(
        self,
        state: OptimizerState,
        soc: float,
        harvest_power_w: float,
        priority: PacketPriority,
        has_packet: bool,
        packet_is_critical: bool,
    ) -> ControlDecision:
        transmit = has_packet and soc >= self.config.threshold_transmit_soc
        level = self._policy.base_level_for_soc(soc)
        return ControlDecision(
            transmit=transmit,
            auth_level=level,
            drift=0.0,
            queue=0.0,
            reason=f"threshold({self.config.threshold_transmit_soc})|soc={soc:.2f}",
        )


def create_optimizer(auth: AuthenticationConfig) -> OptimizationStrategy:
    """Factory: build the strategy selected by ``auth.optimizer.strategy``."""
    strategy = auth.optimizer.strategy
    if strategy is OptimizerStrategy.LYAPUNOV:
        return LyapunovStrategy(auth, auth.optimizer)
    if strategy is OptimizerStrategy.GREEDY:
        return GreedyStrategy(auth, auth.optimizer)
    if strategy is OptimizerStrategy.THRESHOLD:
        return ThresholdStrategy(auth, auth.optimizer)
    raise ValueError(f"unknown optimizer strategy: {strategy}")  # pragma: no cover
