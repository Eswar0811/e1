from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

import experiment2.logger as logger_mod
from experiment2.config import Experiment2Config, SerialConfig, SimulationConfig, TimingBackend, TimingConfig
from experiment2.logger import (
    GPIOTimingWindow,
    INA219Logger,
    INA219LoggerError,
    ResultsWriter,
    SoftwareTimingWindow,
    TimingWindowError,
    create_timing_window,
)
from experiment2.models import IterationRecord


def test_software_timing_window_measures_elapsed_time() -> None:
    window = SoftwareTimingWindow()
    window.begin()
    elapsed = window.end()
    assert elapsed >= 0.0


def test_software_timing_window_end_before_begin_raises() -> None:
    window = SoftwareTimingWindow()
    with pytest.raises(TimingWindowError):
        window.end()


def test_gpio_timing_window_is_a_documented_stub() -> None:
    window = GPIOTimingWindow(pin=5)
    assert window.pin == 5
    with pytest.raises(NotImplementedError):
        window.begin()
    with pytest.raises(NotImplementedError):
        window.end()


def test_create_timing_window_software() -> None:
    cfg = Experiment2Config(timing=TimingConfig(backend=TimingBackend.SOFTWARE))
    assert isinstance(create_timing_window(cfg), SoftwareTimingWindow)


def test_create_timing_window_gpio() -> None:
    cfg = Experiment2Config(timing=TimingConfig(backend=TimingBackend.GPIO))
    window = create_timing_window(cfg)
    assert isinstance(window, GPIOTimingWindow)


def test_create_timing_window_unknown_backend_raises() -> None:
    fake_config = SimpleNamespace(timing=SimpleNamespace(backend="bogus", gpio=SimpleNamespace(pin=1)))
    with pytest.raises(ValueError, match="unknown timing backend"):
        create_timing_window(fake_config)  # type: ignore[arg-type]


def test_ina219_logger_simulated_requires_start() -> None:
    logger = INA219Logger(Experiment2Config(), primitive="puf")
    with pytest.raises(INA219LoggerError):
        logger.read()


def test_ina219_logger_simulated_read_derives_power() -> None:
    logger = INA219Logger(Experiment2Config(), primitive="puf")
    logger.start()
    sample = logger.read()
    assert sample.power_w == pytest.approx(sample.voltage_v * sample.current_a)
    assert sample.voltage_v > 0.0
    logger.stop()
    assert not logger.is_connected


def test_ina219_logger_simulated_sample_spans_duration() -> None:
    cfg = Experiment2Config(sampling_rate=100)
    logger = INA219Logger(cfg, primitive="ascon")
    with logger:
        samples = logger.sample(duration_s=0.05)
    assert len(samples) >= 2
    span = samples[-1].timestamp - samples[0].timestamp
    assert span == pytest.approx(0.05, abs=1e-6)


def test_ina219_logger_different_primitives_use_different_nominal_current() -> None:
    cfg = Experiment2Config(simulation=SimulationConfig(current_noise_a=0.0, voltage_noise_v=0.0))
    puf_logger = INA219Logger(cfg, primitive="puf")
    ecdh_logger = INA219Logger(cfg, primitive="ecdh")
    with puf_logger:
        puf_sample = puf_logger.read()
    with ecdh_logger:
        ecdh_sample = ecdh_logger.read()
    assert ecdh_sample.current_a > puf_sample.current_a


def test_ina219_logger_serial_mode_without_port_raises() -> None:
    cfg = Experiment2Config(simulation=SimulationConfig(enabled=False), serial=SerialConfig(port=None))
    logger = INA219Logger(cfg, primitive="puf")
    with pytest.raises(INA219LoggerError):
        logger.start()


def test_ina219_logger_sample_before_start_raises() -> None:
    logger = INA219Logger(Experiment2Config(), primitive="puf")
    with pytest.raises(INA219LoggerError):
        logger.sample(0.01)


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
    """Stands in for the ``serial`` module (``experiment2.logger._pyserial``)."""

    SerialException = _FakeSerialException

    def __init__(self, port_factory) -> None:
        self._port_factory = port_factory

    def Serial(self, port: str, baudrate: int, timeout: float):  # noqa: N802 - mirrors pyserial's API
        return self._port_factory(port, baudrate, timeout)


def _serial_config() -> Experiment2Config:
    return Experiment2Config(simulation=SimulationConfig(enabled=False), serial=SerialConfig(port="/dev/fake"))


def test_ina219_logger_serial_mode_without_pyserial_installed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(logger_mod, "_pyserial", None)
    logger = INA219Logger(_serial_config(), primitive="puf")
    with pytest.raises(INA219LoggerError, match="pyserial is not installed"):
        logger.start()


def test_ina219_logger_serial_start_failure_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    def _raise(*args: object, **kwargs: object) -> None:
        raise _FakeSerialException("port busy")

    monkeypatch.setattr(logger_mod, "_pyserial", _FakeSerialModule(_raise))
    logger = INA219Logger(_serial_config(), primitive="puf")
    with pytest.raises(INA219LoggerError, match="failed to open serial port"):
        logger.start()


def test_ina219_logger_serial_read_and_sample(monkeypatch: pytest.MonkeyPatch) -> None:
    lines = [b"3.30,0.010,100.0\n", b"3.31,0.011\n", b"3.29,0.009,102.0\n"]
    port = _FakeSerialPort(lines)
    monkeypatch.setattr(logger_mod, "_pyserial", _FakeSerialModule(lambda *a, **kw: port))

    logger = INA219Logger(_serial_config(), primitive="puf")
    logger.start()
    first = logger.read()
    assert first.voltage_v == pytest.approx(3.30)
    assert first.current_a == pytest.approx(0.010)
    assert first.timestamp == pytest.approx(100.0)

    second = logger.read()  # no explicit timestamp column -> falls back to time.time()
    assert second.voltage_v == pytest.approx(3.31)

    logger.stop()
    assert port.closed


def test_ina219_logger_serial_sample_reads_n_lines(monkeypatch: pytest.MonkeyPatch) -> None:
    lines = [b"3.3,0.01,%d\n" % i for i in range(10)]
    port = _FakeSerialPort(lines)
    monkeypatch.setattr(logger_mod, "_pyserial", _FakeSerialModule(lambda *a, **kw: port))

    cfg = _serial_config()
    with INA219Logger(cfg, primitive="puf") as logger:
        samples = logger.sample(duration_s=0.005)  # sampling_rate=1000 -> 5 samples requested
    assert len(samples) == 5


def test_ina219_logger_serial_empty_line_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    port = _FakeSerialPort([])
    monkeypatch.setattr(logger_mod, "_pyserial", _FakeSerialModule(lambda *a, **kw: port))
    with INA219Logger(_serial_config(), primitive="puf") as logger:
        with pytest.raises(INA219LoggerError, match="no data from serial port"):
            logger.read()


def test_ina219_logger_serial_malformed_line_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    port = _FakeSerialPort([b"not-a-valid-line\n"])
    monkeypatch.setattr(logger_mod, "_pyserial", _FakeSerialModule(lambda *a, **kw: port))
    with INA219Logger(_serial_config(), primitive="puf") as logger:
        with pytest.raises(INA219LoggerError, match="malformed INA219 serial line"):
            logger.read()


def test_ina219_logger_save_csv(tmp_path: Path) -> None:
    cfg = Experiment2Config()
    logger = INA219Logger(cfg, primitive="puf")
    with logger:
        samples = logger.sample(0.01)
    out_path = INA219Logger.save_csv(samples, tmp_path / "trace.csv")
    assert out_path.exists()
    content = out_path.read_text(encoding="utf-8")
    assert "voltage_v" in content.splitlines()[0]
    assert len(content.splitlines()) == len(samples) + 1


def test_results_writer_writes_header_once_and_appends_rows(tmp_path: Path) -> None:
    csv_path = tmp_path / "puf.csv"
    record = IterationRecord(
        timestamp=1.0,
        primitive="puf",
        iteration=0,
        voltage_v=3.3,
        current_a=0.006,
        power_w=0.0198,
        energy_j=1e-6,
        duration_s=0.001,
    )
    with ResultsWriter(csv_path) as writer:
        writer.log(record)
    with ResultsWriter(csv_path) as writer:
        writer.log(record)

    lines = csv_path.read_text(encoding="utf-8").splitlines()
    assert lines[0].split(",") == [
        "timestamp",
        "primitive",
        "iteration",
        "voltage",
        "current",
        "power",
        "energy",
        "duration",
    ]
    assert len(lines) == 3  # header + 2 rows, no duplicate header
