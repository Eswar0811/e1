"""Builds the active :class:`PacketSource` from configuration alone.

This is the single choke point through which the "simulation vs. real
hardware" decision flows. Nothing else in the codebase branches on
``SourceType`` — see the module docstring of :mod:`fog.io.base`.
"""

from __future__ import annotations

from pathlib import Path

from fog.config.loader import resolve_path
from fog.config.schema import AuthConfig, SimulationConfig, SourceConfig, SourceType
from fog.io.base import PacketSource
from fog.io.binary_file_source import BinaryFilePacketSource
from fog.io.csv_source import CsvPacketSource
from fog.io.json_source import JsonPacketSource
from fog.io.replay_source import ReplayPacketSource
from fog.io.serial_source import SerialPacketSource
from fog.io.simulation_source import SimulationPacketSource


def create_packet_source(
    source_config: SourceConfig,
    *,
    simulation_config: SimulationConfig | None = None,
    auth_config: AuthConfig | None = None,
) -> PacketSource:
    params = source_config.params

    if source_config.type == SourceType.SIMULATION:
        if simulation_config is None or auth_config is None:
            raise ValueError("simulation source requires simulation_config and auth_config")
        return SimulationPacketSource(simulation_config, auth_config)

    if source_config.type == SourceType.BINARY_FILE:
        return BinaryFilePacketSource(
            path=resolve_path(Path(params["path"])),
            ack_path=resolve_path(Path(params["ack_path"])) if "ack_path" in params else None,
        )

    if source_config.type == SourceType.JSON_FILE:
        return JsonPacketSource(path=resolve_path(Path(params["path"])))

    if source_config.type == SourceType.CSV_FILE:
        return CsvPacketSource(path=resolve_path(Path(params["path"])))

    if source_config.type == SourceType.SERIAL:
        return SerialPacketSource(
            port=params["port"],
            baudrate=int(params.get("baudrate", 115200)),
            timeout_s=float(params.get("timeout_s", 1.0)),
        )

    if source_config.type == SourceType.REPLAY:
        return ReplayPacketSource(
            path=resolve_path(Path(params["path"])),
            speed_factor=float(params.get("speed_factor", 1.0)),
            loop=bool(params.get("loop", False)),
        )

    raise ValueError(f"unknown source type {source_config.type!r}")
