"""Pydantic schemas for every configuration file used by the fog application.

Nothing in the rest of the codebase should hardcode a tunable value — it
should come from one of these models, loaded by :mod:`fog.config.loader`.
"""

from __future__ import annotations

from enum import StrEnum
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class SourceType(StrEnum):
    """Identifies which :class:`fog.io.base.PacketSource` implementation to use.

    Switching hardware in only requires changing ``source.type`` (and its
    ``params``) in ``config.yaml`` — no other file or line of code changes.
    """

    SIMULATION = "simulation"
    BINARY_FILE = "binary_file"
    JSON_FILE = "json_file"
    CSV_FILE = "csv_file"
    SERIAL = "serial"
    REPLAY = "replay"


class KeyProviderType(StrEnum):
    SIMULATED = "simulated"
    FIRMWARE = "firmware"


class LogLevel(StrEnum):
    DEBUG = "DEBUG"
    INFO = "INFO"
    WARNING = "WARNING"
    ERROR = "ERROR"
    CRITICAL = "CRITICAL"


class _StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", validate_assignment=True)


class SourceConfig(_StrictModel):
    """Configuration for the active :class:`PacketSource`."""

    type: SourceType = SourceType.SIMULATION
    params: dict[str, Any] = Field(default_factory=dict)


class DashboardConfig(_StrictModel):
    enabled: bool = True
    dark_mode: bool = True
    refresh_interval_s: float = 2.0
    max_points: int = 500


class AppConfig(_StrictModel):
    """Top-level ``config.yaml`` — wires together the other config files."""

    app_name: str = "eh-clap-fog"
    fog_node_id: int = 1
    environment: str = "simulation"
    source: SourceConfig = Field(default_factory=SourceConfig)
    dashboard: DashboardConfig = Field(default_factory=DashboardConfig)
    simulation_config_path: Path = Path("fog/config/simulation.yaml")
    authentication_config_path: Path = Path("fog/config/authentication.yaml")
    database_config_path: Path = Path("fog/config/database.yaml")
    logging_config_path: Path = Path("fog/config/logging.yaml")
    testbed_config_path: Path = Path("fog/config/testbed.yaml")


class SimulationConfig(_StrictModel):
    """``simulation.yaml`` — controls the synthetic traffic generator."""

    seed: int | None = 1234
    num_nodes: int = 5
    node_id_start: int = 1
    packet_rate_hz: float = 2.0
    duration_s: float | None = 60.0
    jitter_ms: float = 50.0
    payload_size_min: int = 8
    payload_size_max: int = 64
    rssi_min: float = -120.0
    rssi_max: float = -40.0
    snr_min: float = -5.0
    snr_max: float = 12.0
    attack_probability: float = 0.10
    replay_attack_ratio: float = 0.4
    bad_crc_ratio: float = 0.2
    bad_key_ratio: float = 0.2
    stale_timestamp_ratio: float = 0.2
    heartbeat_every_n: int = 20


class ReplayProtectionConfig(_StrictModel):
    """Nested inside ``authentication.yaml``: replay-attack defenses."""

    sliding_window_size: int = 64
    nonce_cache_size: int = 4096
    nonce_cache_ttl_s: float = 3600.0
    sequence_cache_size: int = 4096
    max_timestamp_drift_s: float = 30.0
    expire_sweep_interval_s: float = 60.0


class AuthConfig(_StrictModel):
    """``authentication.yaml`` — authentication engine + key material."""

    key_provider: KeyProviderType = KeyProviderType.SIMULATED
    default_auth_level: str = "HMAC_SHA256"
    hmac_digest_size: int = 16
    auth_timeout_s: float = 5.0
    max_timestamp_drift_s: float = 30.0
    simulated_keys: dict[int, str] = Field(default_factory=dict)
    firmware_key_store_path: Path | None = None
    replay: ReplayProtectionConfig = Field(default_factory=ReplayProtectionConfig)


class ChannelModelConfig(_StrictModel):
    """Radio-channel impairments applied by :class:`fog.testbed.channel.ChannelModel`."""

    loss_probability: float = 0.02
    delay_ms_min: float = 5.0
    delay_ms_max: float = 80.0
    jitter_ms: float = 15.0
    corruption_probability: float = 0.01
    duplicate_probability: float = 0.01
    out_of_order_probability: float = 0.03
    noise_floor_db: float = -110.0


class PacketMixConfig(_StrictModel):
    """Relative weights for each :class:`fog.testbed.packet_types.PacketKind`.

    Weights need not sum to 1 — they are normalized at selection time.
    """

    normal: float = 0.80
    corrupted: float = 0.03
    tampered: float = 0.03
    replay: float = 0.03
    delayed: float = 0.02
    duplicate: float = 0.02
    oversized: float = 0.02
    empty: float = 0.02
    random: float = 0.015
    malformed: float = 0.015


class EnergyModelConfig(_StrictModel):
    """Energy-harvesting model applied per :class:`fog.testbed.node.VirtualNode`."""

    energy_start_min: float = 40.0
    energy_start_max: float = 100.0
    tx_cost: float = 3.0
    # Averages to roughly tx_cost so a node's energy random-walks around
    # equilibrium by default instead of draining to zero mid-run — that
    # deliberate imbalance is what LowEnergyScenario overrides to create.
    harvest_rate_min: float = 1.0
    harvest_rate_max: float = 5.0
    low_energy_threshold: float = 15.0


class TestbedConfig(_StrictModel):
    """``testbed.yaml`` — the multi-node software testbed (Phase C)."""

    __test__ = False  # not a pytest test class despite the name prefix

    seed: int | None = 4242
    node_count: int = 5
    node_id_start: int = 1
    packet_rate_hz: float = 1.0
    # Every event replays the real HMAC-verify + parse + replay-check
    # pipeline in pure Python (deliberately — see fog/testbed/engine.py),
    # so this is tuned to keep an interactive `fog testbed run` inside
    # roughly a minute of wall clock; raise it (`--max-events`) for large
    # sweeps you're willing to let run longer. `RunSummary.truncated`
    # reports whether this cap was hit before `duration_s` was reached.
    max_events: int = 200_000
    channel: ChannelModelConfig = Field(default_factory=ChannelModelConfig)
    packet_mix: PacketMixConfig = Field(default_factory=PacketMixConfig)
    energy: EnergyModelConfig = Field(default_factory=EnergyModelConfig)
    report_formats: list[str] = Field(default_factory=lambda: ["csv", "markdown", "excel", "latex", "png", "pdf"])
    output_dir: Path = Path("fog/data/testbed_runs")
    db_path: Path = Path("fog/data/testbed.db")


class DatabaseConfig(_StrictModel):
    """``database.yaml`` — persistence backend."""

    backend: str = "sqlite"
    path: Path = Path("fog/data/fog.db")
    export_dir: Path = Path("fog/data/exports")
    batch_size: int = 50
    retention_days: int | None = 30


class LoggingConfig(_StrictModel):
    """``logging.yaml`` — structured logging sinks."""

    level: LogLevel = LogLevel.INFO
    console_enabled: bool = True
    console_json: bool = False
    file_enabled: bool = True
    file_path: Path = Path("fog/data/logs/fog.log")
    json_enabled: bool = True
    json_path: Path = Path("fog/data/logs/fog.jsonl")
    csv_enabled: bool = True
    csv_path: Path = Path("fog/data/logs/fog.csv")
    max_bytes: int = 5_000_000
    backup_count: int = 5
