"""Loads and validates the puf_simulation YAML configuration files.

Mirrors ``fog/config/loader.py``: each YAML file is parsed then validated
into a strict pydantic model; :func:`load_full_config` bundles all of them.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from puf_simulation.config.schema import (
    AppConfig,
    CryptoConfig,
    EnrollmentConfig,
    PlotsConfig,
    ReconstructionConfig,
    SyntheticConfig,
)

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_APP_CONFIG_PATH = PROJECT_ROOT / "puf_simulation" / "config" / "config.yaml"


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
class PufConfig:
    """Bundle of every validated config section the framework needs."""

    app: AppConfig
    synthetic: SyntheticConfig
    enrollment: EnrollmentConfig
    reconstruction: ReconstructionConfig
    crypto: CryptoConfig
    plots: PlotsConfig


def load_app_config(path: Path | None = None) -> AppConfig:
    data = load_yaml(path or DEFAULT_APP_CONFIG_PATH)
    return AppConfig.model_validate(data)


def load_synthetic_config(app: AppConfig) -> SyntheticConfig:
    return SyntheticConfig.model_validate(load_yaml(Path(app.synthetic_config_path)))


def load_enrollment_config(app: AppConfig) -> EnrollmentConfig:
    return EnrollmentConfig.model_validate(load_yaml(Path(app.enrollment_config_path)))


def load_reconstruction_config(app: AppConfig) -> ReconstructionConfig:
    return ReconstructionConfig.model_validate(load_yaml(Path(app.reconstruction_config_path)))


def load_crypto_config(app: AppConfig) -> CryptoConfig:
    return CryptoConfig.model_validate(load_yaml(Path(app.crypto_config_path)))


def load_plots_config(app: AppConfig) -> PlotsConfig:
    return PlotsConfig.model_validate(load_yaml(Path(app.plots_config_path)))


def load_full_config(path: Path | None = None) -> PufConfig:
    """Load ``config.yaml`` and every file it references into one bundle."""
    app = load_app_config(path)
    return PufConfig(
        app=app,
        synthetic=load_synthetic_config(app),
        enrollment=load_enrollment_config(app),
        reconstruction=load_reconstruction_config(app),
        crypto=load_crypto_config(app),
        plots=load_plots_config(app),
    )


def resolve_path(path: Path) -> Path:
    """Public helper so other modules can resolve config-relative paths consistently."""
    return _resolve(path)
