"""Shared pytest fixtures: isolated configs/keys/packets, no dependency on
the real fog/data directory or the checked-in config.yaml files.
"""

from __future__ import annotations

import os
import time
from pathlib import Path

import pytest

from fog.auth.crypto import compute_tag
from fog.auth.keystore import KeyStore, SimulatedKeyProvider
from fog.config.loader import FogConfig
from fog.config.schema import (
    AppConfig,
    AuthConfig,
    DatabaseConfig,
    LoggingConfig,
    ReplayProtectionConfig,
    SimulationConfig,
    TestbedConfig,
)
from fog.protocol.enums import AuthLevel, PacketType
from fog.protocol.packet import Packet

NODE_ID = 1
TEST_KEY = bytes.fromhex("00112233445566778899aabbccddeeff00112233445566778899aabbccddee"[:32])


@pytest.fixture
def key_hex() -> str:
    return TEST_KEY.hex()


@pytest.fixture
def auth_config(key_hex: str) -> AuthConfig:
    return AuthConfig(
        simulated_keys={NODE_ID: key_hex, 2: key_hex},
        max_timestamp_drift_s=30.0,
        replay=ReplayProtectionConfig(sliding_window_size=8, nonce_cache_size=64, sequence_cache_size=64),
    )


@pytest.fixture
def key_store(auth_config: AuthConfig) -> KeyStore:
    return KeyStore(SimulatedKeyProvider(auth_config.simulated_keys))


@pytest.fixture
def database_config(tmp_path: Path) -> DatabaseConfig:
    return DatabaseConfig(path=tmp_path / "fog.db", export_dir=tmp_path / "exports")


@pytest.fixture
def logging_config(tmp_path: Path) -> LoggingConfig:
    return LoggingConfig(
        console_enabled=False,
        file_path=tmp_path / "logs" / "fog.log",
        json_path=tmp_path / "logs" / "fog.jsonl",
        csv_path=tmp_path / "logs" / "fog.csv",
    )


@pytest.fixture
def simulation_config() -> SimulationConfig:
    return SimulationConfig(
        seed=42,
        num_nodes=2,
        node_id_start=1,
        packet_rate_hz=1000.0,  # fast, tests shouldn't sleep meaningfully
        duration_s=None,
        jitter_ms=0.0,
    )


def make_signed_packet(
    node_id: int = NODE_ID,
    key: bytes = TEST_KEY,
    sequence_number: int = 1,
    timestamp: int | None = None,
    payload: bytes = b"hello-world",
    packet_type: PacketType = PacketType.DATA,
) -> Packet:
    packet = Packet(
        node_id=node_id,
        packet_type=packet_type,
        auth_level=AuthLevel.HMAC_SHA256,
        timestamp=timestamp if timestamp is not None else int(time.time()),
        sequence_number=sequence_number,
        nonce=os.urandom(8),
        payload=payload,
        rssi=-70.0,
        snr=6.0,
    )
    packet.auth_tag = compute_tag(key, packet, digest_size=16).ljust(16, b"\x00")
    packet.serialize()  # populates packet.crc
    return packet


@pytest.fixture
def signed_packet() -> Packet:
    return make_signed_packet()


@pytest.fixture
def testbed_config(tmp_path: Path) -> TestbedConfig:
    return TestbedConfig(
        seed=123,
        node_count=3,
        node_id_start=1,
        packet_rate_hz=50.0,  # fast virtual scheduling; tests don't rely on real-time pacing
        max_events=20_000,
        output_dir=tmp_path / "testbed_runs",
        db_path=tmp_path / "testbed.db",
    )


@pytest.fixture
def fog_config(
    auth_config: AuthConfig,
    database_config: DatabaseConfig,
    logging_config: LoggingConfig,
    simulation_config: SimulationConfig,
    testbed_config: TestbedConfig,
) -> FogConfig:
    return FogConfig(
        app=AppConfig(),
        simulation=simulation_config,
        auth=auth_config,
        database=database_config,
        logging=logging_config,
        testbed=testbed_config,
    )
