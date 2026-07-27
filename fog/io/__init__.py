"""Transport abstraction: swap simulation/file/serial sources with one config change."""

from fog.io.base import PacketSource, PacketSourceError, RawFrame
from fog.io.binary_file_source import BinaryFilePacketSource
from fog.io.csv_source import CsvPacketSource
from fog.io.factory import create_packet_source
from fog.io.json_source import JsonPacketSource
from fog.io.replay_source import ReplayPacketSource
from fog.io.serial_source import SerialPacketSource
from fog.io.simulation_source import SimulationPacketSource

__all__ = [
    "BinaryFilePacketSource",
    "CsvPacketSource",
    "JsonPacketSource",
    "PacketSource",
    "PacketSourceError",
    "RawFrame",
    "ReplayPacketSource",
    "SerialPacketSource",
    "SimulationPacketSource",
    "create_packet_source",
]
