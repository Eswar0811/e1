from __future__ import annotations

from energy_simulation.config.schema import BatteryCellConfig, BatteryConfig, StorageKind, SupercapConfig
from energy_simulation.storage.models import Battery, Supercapacitor, create_storage


def test_supercap_energy_matches_half_cv2():
    cfg = SupercapConfig(capacitance_f=2.0, initial_voltage_v=2.0, max_voltage_v=2.7, min_voltage_v=0.5)
    cap = Supercapacitor(cfg)
    assert abs(cap.energy_j - 0.5 * 2.0 * 2.0**2) < 1e-9
    assert 0.0 <= cap.soc <= 1.0


def test_supercap_absorb_then_deliver_loses_to_esr():
    cap = Supercapacitor(SupercapConfig(esr_ohm=0.1, initial_voltage_v=1.5))
    before = cap.energy_j
    cap.absorb(0.1, 1.0)
    assert cap.energy_j > before  # net gain despite ESR loss
    ok = cap.deliver(0.05)
    assert ok


def test_supercap_deliver_fails_below_cutoff():
    cap = Supercapacitor(SupercapConfig(initial_voltage_v=0.55, min_voltage_v=0.5, max_voltage_v=2.7))
    assert cap.deliver(10.0) is False  # not enough usable energy


def test_supercap_leakage_discharges():
    cap = Supercapacitor(SupercapConfig(leakage_current_a=1e-3, initial_voltage_v=2.0))
    before = cap.energy_j
    lost = cap.apply_leakage(100.0)
    assert lost > 0
    assert cap.energy_j < before


def test_supercap_absorb_clamps_at_full():
    cap = Supercapacitor(SupercapConfig(initial_voltage_v=2.69, max_voltage_v=2.7))
    stored = cap.absorb(100.0, 1.0)
    assert cap.soc <= 1.0
    assert stored >= 0


def test_battery_soc_and_voltage_track_charge():
    bat = Battery(BatteryCellConfig(capacity_mah=100.0, nominal_voltage_v=3.7, initial_soc=0.5, cutoff_voltage_v=3.0))
    assert abs(bat.soc - 0.5) < 1e-6
    assert 3.0 < bat.voltage_v < 3.7
    bat.absorb(bat.capacity_j, 1.0)
    assert bat.soc > 0.5


def test_battery_self_discharge():
    bat = Battery(BatteryCellConfig(self_discharge_per_day=0.5, initial_soc=1.0))
    before = bat.energy_j
    bat.apply_leakage(86400.0)
    assert bat.energy_j < before


def test_battery_deliver_fails_when_empty():
    bat = Battery(BatteryCellConfig(initial_soc=0.0, cutoff_voltage_v=3.0))
    assert bat.deliver(1.0) is False


def test_factory_selects_kind():
    superc = create_storage(BatteryConfig(kind=StorageKind.SUPERCAPACITOR))
    batt = create_storage(BatteryConfig(kind=StorageKind.BATTERY))
    assert isinstance(superc, Supercapacitor)
    assert isinstance(batt, Battery)
