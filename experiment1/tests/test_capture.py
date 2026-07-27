from __future__ import annotations

import zlib
from pathlib import Path

import numpy as np
import pytest

import experiment1.capture as capture_mod
from experiment1.capture import (
    SerialSRAMSource,
    SimulatedSRAMSource,
    SRAMCapture,
    SRAMCaptureError,
    create_sram_source,
)
from experiment1.config import Experiment1Config, SerialConfig, SimulationConfig


def _sim_config(bit_length: int = 2048, **kwargs) -> Experiment1Config:
    return Experiment1Config(bit_length=bit_length, simulation=SimulationConfig(enabled=True, seed=1, **kwargs))


def test_simulated_source_requires_connect() -> None:
    source = SimulatedSRAMSource(_sim_config(), "node01")
    with pytest.raises(SRAMCaptureError):
        source.read_capture(0)


def test_simulated_source_produces_correct_bit_length() -> None:
    source = SimulatedSRAMSource(_sim_config(bit_length=2048), "node01")
    with source:
        capture = source.read_capture(0)
    assert capture.num_bits == 2048
    assert capture.metadata.source == "simulated"
    assert capture.metadata.crc32_ok


def test_simulated_source_rejects_non_byte_aligned_bit_length() -> None:
    with pytest.raises(SRAMCaptureError, match="multiple of 8"):
        SimulatedSRAMSource(_sim_config(bit_length=10), "node01")


def test_simulated_source_deterministic_given_seed() -> None:
    a = SimulatedSRAMSource(_sim_config(bit_length=2048), "node01")
    b = SimulatedSRAMSource(_sim_config(bit_length=2048), "node01")
    with a, b:
        capture_a = a.read_capture(0)
        capture_b = b.read_capture(0)
    assert list(capture_a.bits) == list(capture_b.bits)


def test_simulated_source_different_boards_differ() -> None:
    a = SimulatedSRAMSource(_sim_config(bit_length=2048), "node01")
    b = SimulatedSRAMSource(_sim_config(bit_length=2048), "node02")
    with a, b:
        capture_a = a.read_capture(0)
        capture_b = b.read_capture(0)
    assert capture_a.metadata.device_id != capture_b.metadata.device_id


def test_create_sram_source_simulated() -> None:
    source = create_sram_source(_sim_config(), "node01")
    assert isinstance(source, SimulatedSRAMSource)


def test_create_sram_source_serial() -> None:
    cfg = Experiment1Config(simulation=SimulationConfig(enabled=False))
    source = create_sram_source(cfg, "node01")
    assert isinstance(source, SerialSRAMSource)


def test_serial_source_missing_port_raises() -> None:
    cfg = Experiment1Config(simulation=SimulationConfig(enabled=False), serial=SerialConfig(ports={"node01": None}))
    source = SerialSRAMSource(cfg, "node01")
    with pytest.raises(SRAMCaptureError, match="not configured"):
        source.connect()


def test_serial_source_missing_pyserial_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(capture_mod, "_pyserial", None)
    cfg = Experiment1Config(
        simulation=SimulationConfig(enabled=False), serial=SerialConfig(ports={"node01": "/dev/fake"})
    )
    source = SerialSRAMSource(cfg, "node01")
    with pytest.raises(SRAMCaptureError, match="pyserial is not installed"):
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


def _frame(
    bit_length: int, *, board: str = "node01", index: int = 0, bad_crc: bool = False, data: bytes | None = None
) -> list[bytes]:
    payload = data if data is not None else bytes(i % 256 for i in range(bit_length // 8))
    crc = zlib.crc32(payload) if not bad_crc else zlib.crc32(payload) ^ 0xFFFFFFFF
    return [
        b"BEGIN_CAPTURE\n",
        b"DEVICE_ID=ABCDEF123456\n",
        b"TIMESTAMP=12345\n",
        f"CAPTURE={index}\n".encode(),
        b"FW_VERSION=1.0.0\n",
        b"GIT_HASH=deadbee\n",
        f"BIT_LENGTH={bit_length}\n".encode(),
        f"DATA={payload.hex()}\n".encode(),
        f"CRC32={crc:08x}\n".encode(),
        b"END_CAPTURE\n",
    ]


def _serial_config(bit_length: int = 256) -> Experiment1Config:
    return Experiment1Config(
        bit_length=bit_length,
        simulation=SimulationConfig(enabled=False),
        serial=SerialConfig(ports={"node01": "/dev/fake"}),
    )


def test_serial_source_parses_valid_frame(monkeypatch: pytest.MonkeyPatch) -> None:
    port = _FakeSerialPort(_frame(256))
    monkeypatch.setattr(capture_mod, "_pyserial", _FakeSerialModule(lambda *a, **kw: port))
    source = SerialSRAMSource(_serial_config(256), "node01")
    with source:
        capture = source.read_capture(0)
    assert capture.num_bits == 256
    assert capture.metadata.device_id == "ABCDEF123456"
    assert capture.metadata.crc32_ok
    source.disconnect()
    assert port.closed


def test_serial_source_flags_crc_mismatch(monkeypatch: pytest.MonkeyPatch) -> None:
    port = _FakeSerialPort(_frame(256, bad_crc=True))
    monkeypatch.setattr(capture_mod, "_pyserial", _FakeSerialModule(lambda *a, **kw: port))
    source = SerialSRAMSource(_serial_config(256), "node01")
    with source:
        capture = source.read_capture(0)
    assert not capture.metadata.crc32_ok


def test_serial_source_skips_log_lines_before_begin(monkeypatch: pytest.MonkeyPatch) -> None:
    lines = [b"INFO board booted\n", b"WARN low battery\n", *_frame(256)]
    port = _FakeSerialPort(lines)
    monkeypatch.setattr(capture_mod, "_pyserial", _FakeSerialModule(lambda *a, **kw: port))
    source = SerialSRAMSource(_serial_config(256), "node01")
    with source:
        capture = source.read_capture(0)
    assert capture.num_bits == 256


def test_serial_source_missing_begin_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    port = _FakeSerialPort([])
    monkeypatch.setattr(capture_mod, "_pyserial", _FakeSerialModule(lambda *a, **kw: port))
    source = SerialSRAMSource(_serial_config(256), "node01")
    with source, pytest.raises(SRAMCaptureError, match="expected BEGIN_CAPTURE"):
        source.read_capture(0)


def test_serial_source_malformed_line_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    lines = [b"BEGIN_CAPTURE\n", b"not-a-key-value-line\n", b"END_CAPTURE\n"]
    port = _FakeSerialPort(lines)
    monkeypatch.setattr(capture_mod, "_pyserial", _FakeSerialModule(lambda *a, **kw: port))
    source = SerialSRAMSource(_serial_config(256), "node01")
    with source, pytest.raises(SRAMCaptureError, match="malformed capture line"):
        source.read_capture(0)


def test_serial_source_missing_required_field_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    lines = [b"BEGIN_CAPTURE\n", b"DEVICE_ID=ABC\n", b"END_CAPTURE\n"]
    port = _FakeSerialPort(lines)
    monkeypatch.setattr(capture_mod, "_pyserial", _FakeSerialModule(lambda *a, **kw: port))
    source = SerialSRAMSource(_serial_config(256), "node01")
    with source, pytest.raises(SRAMCaptureError, match="missing required field"):
        source.read_capture(0)


def test_serial_source_bit_length_mismatch_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    port = _FakeSerialPort(_frame(128))
    monkeypatch.setattr(capture_mod, "_pyserial", _FakeSerialModule(lambda *a, **kw: port))
    source = SerialSRAMSource(_serial_config(256), "node01")  # config expects 256, frame reports 128
    with source, pytest.raises(SRAMCaptureError, match="expects 256"):
        source.read_capture(0)


def test_serial_source_byte_count_mismatch_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    # BIT_LENGTH says 256 (32 bytes) but DATA is only 16 bytes.
    frame = _frame(256, data=bytes(16))
    port = _FakeSerialPort(frame)
    monkeypatch.setattr(capture_mod, "_pyserial", _FakeSerialModule(lambda *a, **kw: port))
    source = SerialSRAMSource(_serial_config(256), "node01")
    with source, pytest.raises(SRAMCaptureError, match="expected 32 bytes"):
        source.read_capture(0)


def test_serial_source_readline_returns_empty_on_timeout(monkeypatch: pytest.MonkeyPatch) -> None:
    port = _FakeSerialPort([])
    monkeypatch.setattr(capture_mod, "_pyserial", _FakeSerialModule(lambda *a, **kw: port))
    source = SerialSRAMSource(_serial_config(256), "node01")
    with source:
        assert source._readline() == ""


def test_serial_source_readline_before_connect_raises() -> None:
    source = SerialSRAMSource(_serial_config(256), "node01")
    with pytest.raises(SRAMCaptureError, match="before connect"):
        source._readline()


def test_sram_capture_detect_board(tmp_path: Path) -> None:
    cfg = _sim_config_with_output(tmp_path)
    orchestrator = SRAMCapture(cfg)
    meta = orchestrator.detect_board("node01")
    assert meta.board == "node01"


def _sim_config_with_output(tmp_path: Path, bit_length: int = 2048) -> Experiment1Config:
    from experiment1.config import OutputConfig

    return Experiment1Config(
        bit_length=bit_length,
        simulation=SimulationConfig(enabled=True, seed=3),
        output=OutputConfig(
            output_dir=str(tmp_path / "results"),
            raw_dir=str(tmp_path / "raw"),
            plots_dir=str(tmp_path / "results" / "plots"),
        ),
    )


def test_sram_capture_persists_bin_json_csv(tmp_path: Path) -> None:
    cfg = _sim_config_with_output(tmp_path)
    orchestrator = SRAMCapture(cfg)
    captures = orchestrator.capture_board("node01", count=3)
    assert len(captures) == 3

    raw_dir = tmp_path / "raw" / "node01"
    assert (raw_dir / "capture_0000.bin").exists()
    assert (raw_dir / "capture_0000.json").exists()
    csv_path = raw_dir / "captures.csv"
    assert csv_path.exists()
    lines = csv_path.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 4  # header + 3 rows


def test_sram_capture_capture_all(tmp_path: Path) -> None:
    cfg = _sim_config_with_output(tmp_path)
    cfg = cfg.model_copy(update={"boards": ["node01", "node02"]})
    orchestrator = SRAMCapture(cfg)
    result = orchestrator.capture_all(boards=["node01", "node02"])
    assert set(result) == {"node01", "node02"}
    assert len(result["node01"]) == cfg.captures_per_board


def test_sram_capture_validate_rejects_wrong_bit_length(tmp_path: Path) -> None:
    # cfg expects 256 bits; build a self-consistent 128-bit RawCapture (so
    # RawCapture's own constructor check passes) to exercise _validate()'s
    # separate check against the *configured* bit_length.
    cfg = _sim_config_with_output(tmp_path, bit_length=256)
    orchestrator = SRAMCapture(cfg)
    from experiment1.models import CaptureMetadata, RawCapture

    bad_capture = RawCapture(
        bits=np.zeros(128, dtype=np.uint8),
        metadata=CaptureMetadata(board="node01", device_id="X", capture_index=0, bit_length=128),
    )
    with pytest.raises(SRAMCaptureError):
        orchestrator._validate(bad_capture)
