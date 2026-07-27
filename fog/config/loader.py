"""Loads and validates the fog application's YAML configuration files."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from fog.config.schema import (
    AppConfig,
    AuthConfig,
    DatabaseConfig,
    LoggingConfig,
    SimulationConfig,
    TestbedConfig,
)

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_APP_CONFIG_PATH = PROJECT_ROOT / "fog" / "config" / "config.yaml"


def _resolve(path: Path) -> Path:
    """Resolve a (possibly relative) path against the project root."""
    return path if path.is_absolute() else (PROJECT_ROOT / path)


def load_yaml(path: Path) -> dict[str, Any]:
    resolved = _resolve(path)
    if not resolved.exists():
        raise FileNotFoundError(f"config file not found: {resolved}")
    with resolved.open("r", encoding="utf-8") as fh:
        data = yaml.safe_load(fh) or {}
    if not isinstance(data, dict):
        raise ValueError(f"{resolved} must contain a YAML mapping at the top level")
    return data


@dataclass(slots=True)
class FogConfig:
    """Bundle of every validated config section the application needs."""

    app: AppConfig
    simulation: SimulationConfig
    auth: AuthConfig
    database: DatabaseConfig
    logging: LoggingConfig
    testbed: TestbedConfig


def load_app_config(path: Path | None = None) -> AppConfig:
    data = load_yaml(path or DEFAULT_APP_CONFIG_PATH)
    return AppConfig.model_validate(data)


def load_simulation_config(app: AppConfig) -> SimulationConfig:
    return SimulationConfig.model_validate(load_yaml(app.simulation_config_path))


def load_auth_config(app: AppConfig) -> AuthConfig:
    return AuthConfig.model_validate(load_yaml(app.authentication_config_path))


def load_database_config(app: AppConfig) -> DatabaseConfig:
    return DatabaseConfig.model_validate(load_yaml(app.database_config_path))


def load_logging_config(app: AppConfig) -> LoggingConfig:
    return LoggingConfig.model_validate(load_yaml(app.logging_config_path))


def load_testbed_config(app: AppConfig) -> TestbedConfig:
    return TestbedConfig.model_validate(load_yaml(app.testbed_config_path))


def load_full_config(path: Path | None = None) -> FogConfig:
    """Load ``config.yaml`` and every file it references into one bundle."""
    app = load_app_config(path)
    return FogConfig(
        app=app,
        simulation=load_simulation_config(app),
        auth=load_auth_config(app),
        database=load_database_config(app),
        logging=load_logging_config(app),
        testbed=load_testbed_config(app),
    )


def resolve_path(path: Path) -> Path:
    """Public helper so other modules can resolve config-relative paths consistently."""
    return _resolve(path)
