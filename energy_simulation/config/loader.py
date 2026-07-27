"""Loads and validates the ``energy_simulation`` YAML configuration files.

Mirrors ``puf_simulation/config/loader.py``: each YAML file is parsed then
validated into a strict pydantic model; :func:`load_full_config` bundles all
of them into an :class:`EnergyConfig`. Every tunable parameter in the whole
framework enters here -- there are no hardcoded physics constants elsewhere.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from energy_simulation.config.schema import (
    AppConfig,
    AuthenticationConfig,
    BatteryConfig,
    HarvestingConfig,
    PlotsConfig,
    SimulationConfig,
)

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_APP_CONFIG_PATH = PROJECT_ROOT / "energy_simulation" / "config" / "config.yaml"


def _resolve(path: Path) -> Path:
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
class EnergyConfig:
    """Bundle of every validated config section the framework needs."""

    app: AppConfig
    harvesting: HarvestingConfig
    battery: BatteryConfig
    authentication: AuthenticationConfig
    simulation: SimulationConfig
    plots: PlotsConfig


def load_app_config(path: Path | None = None) -> AppConfig:
    return AppConfig.model_validate(load_yaml(path or DEFAULT_APP_CONFIG_PATH))


def load_harvesting_config(app: AppConfig) -> HarvestingConfig:
    return HarvestingConfig.model_validate(load_yaml(Path(app.harvesting_config_path)))


def load_battery_config(app: AppConfig) -> BatteryConfig:
    return BatteryConfig.model_validate(load_yaml(Path(app.battery_config_path)))


def load_authentication_config(app: AppConfig) -> AuthenticationConfig:
    return AuthenticationConfig.model_validate(load_yaml(Path(app.authentication_config_path)))


def load_simulation_config(app: AppConfig) -> SimulationConfig:
    return SimulationConfig.model_validate(load_yaml(Path(app.simulation_config_path)))


def load_plots_config(app: AppConfig) -> PlotsConfig:
    return PlotsConfig.model_validate(load_yaml(Path(app.plots_config_path)))


def load_full_config(path: Path | None = None) -> EnergyConfig:
    """Load ``config.yaml`` and every file it references into one bundle."""
    app = load_app_config(path)
    return EnergyConfig(
        app=app,
        harvesting=load_harvesting_config(app),
        battery=load_battery_config(app),
        authentication=load_authentication_config(app),
        simulation=load_simulation_config(app),
        plots=load_plots_config(app),
    )


def resolve_path(path: Path) -> Path:
    """Public helper so other modules can resolve config-relative paths consistently."""
    return _resolve(path)
