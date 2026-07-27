from __future__ import annotations

from pathlib import Path

import pytest

import experiment5.capture as capture_mod
from experiment5.capture import (
    SerialVoltageSource,
    SimulatedVoltageSource,
    VoltageCapture,
    VoltageCaptureError,
    create_voltage_source,
)
from experiment5.config import Experiment5Config, OutputConfig, SerialConfig, SimulationConfig


def _sim_config(**kwargs) -> Experiment5Config:
    return Experiment5Config(simulation=SimulationConfig(enabled=True, seed=1, **kwargs))


def test_simulated_source_requires_connect() -> None:
    source = SimulatedVoltageSource(_sim_config(), 5.0)
    with pytest.raises(VoltageCaptureError):
        source.read_capture(0)


def test_simulated_source_reads_near_target_voltage() -> None:
    source = SimulatedVoltageSource(_sim_config(voltage_noise_v=0.0), 4.5)
    with source:
        record = source.read_capture(0)
    assert record.voltage_v == pytest.approx(4.5)
    assert record.power_w == pytest.approx(record.voltage_v * record.current_a)
    assert record.source == "simulated"


def test_simulated_source_deterministic_given_seed() -> None:
    a = SimulatedVoltageSource(_sim_config(), 4.5)
    b = SimulatedVoltageSource(_sim_config(), 4.5)
    with a, b:
        ra, rb = a.read_capture(0), b.read_capture(0)
    assert ra.voltage_v == pytest.approx(rb.voltage_v)
    assert ra.current_a == pytest.approx(rb.current_a)


def test_create_voltage_source_simulated() -> None:
    source = create_voltage_source(_sim_config(), 5.0)
    assert isinstance(source, SimulatedVoltageSource)


def test_create_voltage_source_serial() -> None:
    cfg = Experiment5Config(simulation=SimulationConfig(enabled=False))
    source = create_voltage_source(cfg, 5.0)
    assert isinstance(source, SerialVoltageSource)


def test_serial_source_missing_port_raises() -> None:
    cfg = Experiment5Config(simulation=SimulationConfig(enabled=False), serial=SerialConfig(port=None))
    source = SerialVoltageSource(cfg, 5.0)
    with pytest.raises(VoltageCaptureError, match="not configured"):
        source.connect()


def test_serial_source_missing_pyserial_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(capture_mod, "_pyserial", None)
    cfg = Experiment5Config(simulation=SimulationConfig(enabled=False), serial=SerialConfig(port="/dev/fake"))
    source = SerialVoltageSource(cfg, 5.0)
    with pytest.raises(VoltageCaptureError, match="pyserial is not installed"):
        source.connect()


class _FakeSerialException(Exception):
    pass


class _FakeSerialPort:
    def __init__(self, lines: list[bytes]) -> None:
        self._lines = list(lines)
        self.closed = False

    def readline(self) -> bytes:
        return self._lines.pop(0) if self._lines else b""

    def close(self) -> None:
        self.closed = True


class _FakeSerialModule:
    SerialException = _FakeSerialException

    def __init__(self, port_factory) -> None:
        self._port_factory = port_factory

    def Serial(self, port: str, baudrate: int, timeout: float):  # noqa: N802 - mirrors pyserial's API
        return self._port_factory(port, baudrate, timeout)


def _serial_config() -> Experiment5Config:
    return Experiment5Config(simulation=SimulationConfig(enabled=False), serial=SerialConfig(port="/dev/fake"))


def test_serial_source_parses_valid_line(monkeypatch: pytest.MonkeyPatch) -> None:
    port = _FakeSerialPort([b"CSV,V5.00,12345,4.98,0.030,0.1494,0.0001494,ABCDEF123456\n"])
    monkeypatch.setattr(capture_mod, "_pyserial", _FakeSerialModule(lambda *a, **kw: port))
    source = SerialVoltageSource(_serial_config(), 5.0)
    with source:
        record = source.read_capture(0)
    assert record.voltage_label == "V5.00"
    assert record.voltage_v == pytest.approx(4.98)
    assert record.device_id == "ABCDEF123456"
    assert record.source == "serial"
    source.disconnect()
    assert port.closed


def test_serial_source_skips_log_lines(monkeypatch: pytest.MonkeyPatch) -> None:
    lines = [b"INFO board booted\n", b"CSV,V5.00,1,5.0,0.03,0.15,0.0001,ABC\n"]
    port = _FakeSerialPort(lines)
    monkeypatch.setattr(capture_mod, "_pyserial", _FakeSerialModule(lambda *a, **kw: port))
    source = SerialVoltageSource(_serial_config(), 5.0)
    with source:
        record = source.read_capture(0)
    assert record.device_id == "ABC"


def test_serial_source_timeout_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    port = _FakeSerialPort([])
    monkeypatch.setattr(capture_mod, "_pyserial", _FakeSerialModule(lambda *a, **kw: port))
    source = SerialVoltageSource(_serial_config(), 5.0)
    with source, pytest.raises(VoltageCaptureError, match="timed out"):
        source.read_capture(0)


def test_serial_source_malformed_line_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    port = _FakeSerialPort([b"CSV,too,few,fields\n"])
    monkeypatch.setattr(capture_mod, "_pyserial", _FakeSerialModule(lambda *a, **kw: port))
    source = SerialVoltageSource(_serial_config(), 5.0)
    with source, pytest.raises(VoltageCaptureError, match="malformed CSV line"):
        source.read_capture(0)


def test_serial_source_readline_before_connect_raises() -> None:
    source = SerialVoltageSource(_serial_config(), 5.0)
    with pytest.raises(VoltageCaptureError, match="before connect"):
        source._readline()


def _output_config(tmp_path: Path) -> OutputConfig:
    return OutputConfig(
        output_dir=str(tmp_path / "results"),
        raw_dir=str(tmp_path / "raw"),
        plots_dir=str(tmp_path / "results" / "plots"),
    )


def test_voltage_capture_persists_csv(tmp_path: Path) -> None:
    cfg = Experiment5Config(simulation=SimulationConfig(enabled=True, seed=2), output=_output_config(tmp_path))
    orchestrator = VoltageCapture(cfg)
    records = orchestrator.capture_voltage(4.5, count=5)
    assert len(records) == 5

    csv_path = tmp_path / "raw" / "V4.50.csv"
    assert csv_path.exists()
    lines = csv_path.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 6  # header + 5 rows


def test_voltage_capture_all(tmp_path: Path) -> None:
    cfg = Experiment5Config(
        voltages=[5.0, 4.5],
        captures_per_voltage=3,
        simulation=SimulationConfig(enabled=True, seed=2),
        output=_output_config(tmp_path),
    )
    result = VoltageCapture(cfg).capture_all()
    assert set(result) == {5.0, 4.5}
    assert len(result[5.0]) == 3
