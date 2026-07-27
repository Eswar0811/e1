from __future__ import annotations

from energy_simulation.config.schema import AuthenticationConfig, AuthLevel, OptimizerStrategy
from energy_simulation.core.models import PacketPriority
from energy_simulation.optimization.lyapunov import (
    GreedyStrategy,
    LyapunovStrategy,
    OptimizerState,
    ThresholdStrategy,
    create_optimizer,
)


def _auth(strategy: OptimizerStrategy = OptimizerStrategy.LYAPUNOV, **opt) -> AuthenticationConfig:
    base = AuthenticationConfig()
    optimizer = base.optimizer.model_copy(update={"strategy": strategy, **opt})
    return base.model_copy(update={"optimizer": optimizer})


def test_queue_grows_as_soc_drops_below_target():
    strat = LyapunovStrategy(_auth(), _auth().optimizer)
    state = OptimizerState()
    for _ in range(5):
        strat.update_queue(state, soc=0.1)  # well below target 0.5
    assert state.queue > 0
    assert state.average_reserve == 0.1


def test_high_backlog_prefers_weaker_auth():
    auth = _auth(v_parameter=1.0)  # low V -> energy stability dominates
    strat = LyapunovStrategy(auth, auth.optimizer)
    low_q = OptimizerState(queue=0.0)
    high_q = OptimizerState(queue=100.0)
    d_low = strat.decide(low_q, 0.5, 0.0, PacketPriority.LOW, has_packet=True, packet_is_critical=False)
    d_high = strat.decide(high_q, 0.5, 0.0, PacketPriority.LOW, has_packet=True, packet_is_critical=False)
    weights = auth.levels
    assert weights[d_high.auth_level].security_weight <= weights[d_low.auth_level].security_weight


def test_lyapunov_forces_high_priority_transmit():
    auth = _auth()
    strat = LyapunovStrategy(auth, auth.optimizer)
    state = OptimizerState(queue=1e6)  # extreme backlog -> would normally skip
    d = strat.decide(state, 0.5, 0.0, PacketPriority.HIGH, has_packet=True, packet_is_critical=True)
    assert d.transmit is True


def test_greedy_transmits_when_packet_present():
    auth = _auth(OptimizerStrategy.GREEDY)
    strat = GreedyStrategy(auth, auth.optimizer)
    state = OptimizerState()
    d = strat.decide(state, 0.9, 0.0, PacketPriority.NORMAL, has_packet=True, packet_is_critical=False)
    assert d.transmit is True
    assert d.auth_level is AuthLevel.CRITICAL


def test_threshold_blocks_below_soc():
    auth = _auth(OptimizerStrategy.THRESHOLD, threshold_transmit_soc=0.3)
    strat = ThresholdStrategy(auth, auth.optimizer)
    state = OptimizerState()
    assert strat.decide(state, 0.1, 0.0, PacketPriority.LOW, True, False).transmit is False
    assert strat.decide(state, 0.5, 0.0, PacketPriority.LOW, True, False).transmit is True


def test_factory_dispatch():
    assert isinstance(create_optimizer(_auth(OptimizerStrategy.LYAPUNOV)), LyapunovStrategy)
    assert isinstance(create_optimizer(_auth(OptimizerStrategy.GREEDY)), GreedyStrategy)
    assert isinstance(create_optimizer(_auth(OptimizerStrategy.THRESHOLD)), ThresholdStrategy)
