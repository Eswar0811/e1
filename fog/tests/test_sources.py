from __future__ import annotations

import pytest

from fog.config.schema import SourceConfig, SourceType
from fog.io.base import RawFrame
from fog.io.binary_file_source import BinaryFilePacketSource, write_binary_frames
from fog.io.csv_source import CsvPacketSource, write_csv_rows
from fog.io.factory import create_packet_source
from fog.io.json_source import JsonPacketSource, write_json_lines
from fog.io.replay_source import ReplayPacketSource
from fog.io.simulation_source import SimulationPacketSource
from fog.protocol.enums import ParserFormat
from fog.tests.conftest import make_signed_packet


def test_binary_file_source_roundtrip(tmp_path):
    packets = [make_signed_packet(sequence_number=i) for i in range(3)]
    path = tmp_path / "session.bin"
    write_binary_frames(path, [p.serialize() for p in packets])

    source = BinaryFilePacketSource(path)
    source.connect()
    frames = list(iter(source.receive, None))
    source.disconnect()

    assert len(frames) == 3
    assert all(f.format_hint == ParserFormat.BINARY for f in frames)


def test_binary_file_source_missing_file_raises(tmp_path):
    source = BinaryFilePacketSource(tmp_path / "nope.bin")
    with pytest.raises(Exception):
        source.connect()


def test_json_source_roundtrip(tmp_path):
    packets = [make_signed_packet(sequence_number=i) for i in range(2)]
    path = tmp_path / "session.jsonl"
    write_json_lines(path, [p.toJSON() for p in packets])

    source = JsonPacketSource(path)
    source.connect()
    first = source.receive()
    second = source.receive()
    third = source.receive()
    source.disconnect()

    assert first is not None and first.format_hint == ParserFormat.JSON
    assert second is not None
    assert third is None


def test_csv_source_roundtrip(tmp_path):
    packet = make_signed_packet()
    path = tmp_path / "session.csv"
    write_csv_rows(path, [packet._to_jsonable()])

    source = CsvPacketSource(path)
    source.connect()
    frame = source.receive()
    eof = source.receive()
    source.disconnect()

    assert frame is not None and frame.format_hint == ParserFormat.CSV
    assert eof is None


def test_csv_source_rejects_bad_header(tmp_path):
    path = tmp_path / "bad.csv"
    path.write_text("a,b,c\n1,2,3\n")
    source = CsvPacketSource(path)
    with pytest.raises(Exception):
        source.connect()


def test_replay_source_plays_back_capture(tmp_path):
    packet = make_signed_packet()
    frame = RawFrame(data=packet.serialize(), format_hint=ParserFormat.BINARY)
    path = tmp_path / "capture.jsonl"
    path.write_text(frame.to_capture_line(0.0) + "\n" + frame.to_capture_line(0.01) + "\n")

    source = ReplayPacketSource(path, speed_factor=1000.0)  # fast playback for the test
    source.connect()
    first = source.receive()
    second = source.receive()
    third = source.receive()
    source.disconnect()

    assert first is not None and second is not None
    assert third is None


def test_simulation_source_produces_valid_frames(simulation_config, auth_config):
    source = SimulationPacketSource(simulation_config, auth_config)
    source.connect()
    frame = source.receive()
    source.disconnect()

    assert frame is not None
    assert frame.format_hint == ParserFormat.BINARY
    assert "node_id" in frame.source_meta


def test_factory_dispatches_simulation(simulation_config, auth_config):
    source = create_packet_source(
        SourceConfig(type=SourceType.SIMULATION), simulation_config=simulation_config, auth_config=auth_config
    )
    assert isinstance(source, SimulationPacketSource)


def test_factory_dispatches_binary_file(tmp_path):
    write_binary_frames(tmp_path / "f.bin", [b"\x00" * 10])
    source = create_packet_source(SourceConfig(type=SourceType.BINARY_FILE, params={"path": str(tmp_path / "f.bin")}))
    assert isinstance(source, BinaryFilePacketSource)


def test_factory_rejects_simulation_without_configs():
    with pytest.raises(ValueError):
        create_packet_source(SourceConfig(type=SourceType.SIMULATION))
