from __future__ import annotations

from energy_simulation.config.schema import AuthLevelSpec, OperationCostsConfig
from energy_simulation.core.models import NodeState
from energy_simulation.node.consumption import ConsumptionModel, EnergyLedger


def _model(**kw) -> ConsumptionModel:
    return ConsumptionModel(OperationCostsConfig.model_validate(kw))


def test_ledger_total_sums_categories():
    ledger = EnergyLedger(mcu_active=1.0, lora_tx=2.0, sensor=0.5)
    assert ledger.total() == 3.5
    assert ledger.as_dict()["total"] == 3.5


def test_sleep_cheaper_than_active():
    m = _model(mcu_active_w=0.03, mcu_sleep_w=1e-5)
    active = m.state_dwell_j(NodeState.SENSE, 1.0)
    sleep = m.state_dwell_j(NodeState.SLEEP, 1.0)
    assert sleep < active


def test_idle_states_use_idle_power():
    m = _model(idle_w=0.008)
    cost = m.state_dwell_j(NodeState.HARVEST, 2.0)
    assert cost == 0.008 * 2.0
    assert m.ledger.idle == cost


def test_authenticate_adds_puf_when_enabled():
    m = _model(sram_puf_j=1e-4, authenticate_includes_puf=True)
    spec = AuthLevelSpec(energy_j=5e-4, ascon_rounds=8, security_weight=0.6)
    cost = m.authenticate_j(spec)
    assert cost == 5e-4 + 1e-4
    assert m.ledger.ascon_auth == 5e-4
    assert m.ledger.sram_puf == 1e-4


def test_authenticate_without_puf():
    m = _model(authenticate_includes_puf=False)
    spec = AuthLevelSpec(energy_j=5e-4, ascon_rounds=8, security_weight=0.6)
    assert m.authenticate_j(spec) == 5e-4


def test_transmit_receive_boot_costs_accumulate():
    m = _model(lora_tx_j=0.045, lora_rx_j=0.012)
    m.transmit_j()
    m.receive_j()
    m.boot_j(1e-3)
    assert m.ledger.lora_tx == 0.045
    assert m.ledger.lora_rx == 0.012
    assert m.ledger.boot == 1e-3
