from __future__ import annotations

import pytest

from authentication.config import EnergyConfig, EnergyMonitorType
from authentication.energy_monitor import (
    EnergyMonitorError,
    INA219EnergyMonitor,
    SimulatedEnergyMonitor,
    create_energy_monitor,
)


def test_simulated_monitor_requires_connect() -> None:
    monitor = SimulatedEnergyMonitor(EnergyConfig())
    with pytest.raises(EnergyMonitorError):
        monitor.read()


def test_simulated_monitor_reads_near_nominal_voltage() -> None:
    monitor = SimulatedEnergyMonitor(EnergyConfig(nominal_voltage_v=3.7, min_voltage_v=3.0), seed=42)
    monitor.connect()
    reading = monitor.read()
    assert 3.0 <= reading.voltage_v <= 4.0
    assert reading.current_a >= 0.0
    assert reading.power_w == pytest.approx(reading.voltage_v * reading.current_a)
    monitor.disconnect()


def test_simulated_monitor_slowly_discharges() -> None:
    monitor = SimulatedEnergyMonitor(
        EnergyConfig(nominal_voltage_v=3.7, min_voltage_v=3.0), discharge_per_read_v=0.01, noise_v=0.0, seed=1
    )
    monitor.connect()
    first = monitor.read().voltage_v
    for _ in range(50):
        monitor.read()
    later = monitor.read().voltage_v
    assert later < first


def test_simulated_monitor_recharge() -> None:
    monitor = SimulatedEnergyMonitor(nominal_voltage_v=3.7, min_voltage_v=3.0, discharge_per_read_v=0.05, noise_v=0.0)
    monitor.connect()
    for _ in range(10):
        monitor.read()
    monitor.recharge()
    reading = monitor.read()
    assert reading.voltage_v > 3.5


def test_ina219_monitor_is_a_documented_stub() -> None:
    monitor = INA219EnergyMonitor()
    with pytest.raises(NotImplementedError):
        monitor.connect()
    with pytest.raises(NotImplementedError):
        monitor.read()
    with pytest.raises(NotImplementedError):
        monitor.disconnect()


def test_factory_builds_simulated_monitor() -> None:
    monitor = create_energy_monitor(EnergyConfig(monitor_type=EnergyMonitorType.SIMULATED))
    assert isinstance(monitor, SimulatedEnergyMonitor)


def test_factory_builds_ina219_monitor() -> None:
    monitor = create_energy_monitor(EnergyConfig(monitor_type=EnergyMonitorType.INA219, i2c_bus=2, i2c_address=0x41))
    assert isinstance(monitor, INA219EnergyMonitor)
    assert monitor.i2c_bus == 2
    assert monitor.i2c_address == 0x41


def test_context_manager_connects_and_disconnects() -> None:
    with SimulatedEnergyMonitor(EnergyConfig()) as monitor:
        assert monitor.is_connected
        monitor.read()
    assert not monitor.is_connected
