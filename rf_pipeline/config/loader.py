"""Loads and validates the rf_pipeline YAML configuration files.

Mirrors ``puf_simulation/config/loader.py``: each YAML file is parsed then
validated into a strict pydantic model; :func:`load_full_config` bundles all
of them into one :class:`RFPipelineConfig`.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from rf_pipeline.config.schema import (
    AppConfig,
    DatasetConfig,
    FeatureConfig,
    ModelConfig,
    PlotsConfig,
    PreprocessingConfig,
    SynchronizationConfig,
    TrainingConfig,
    TransformConfig,
)

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_APP_CONFIG_PATH = PROJECT_ROOT / "rf_pipeline" / "config" / "config.yaml"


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
class RFPipelineConfig:
    """Bundle of every validated config section the framework needs."""

    app: AppConfig
    dataset: DatasetConfig
    preprocessing: PreprocessingConfig
    synchronization: SynchronizationConfig
    transforms: TransformConfig
    features: FeatureConfig
    model: ModelConfig
    training: TrainingConfig
    plots: PlotsConfig


def load_app_config(path: Path | None = None) -> AppConfig:
    data = load_yaml(path or DEFAULT_APP_CONFIG_PATH)
    return AppConfig.model_validate(data)


def load_dataset_config(app: AppConfig) -> DatasetConfig:
    return DatasetConfig.model_validate(load_yaml(Path(app.dataset_config_path)))


def load_preprocessing_config(app: AppConfig) -> PreprocessingConfig:
    return PreprocessingConfig.model_validate(load_yaml(Path(app.preprocessing_config_path)))


def load_synchronization_config(app: AppConfig) -> SynchronizationConfig:
    return SynchronizationConfig.model_validate(load_yaml(Path(app.synchronization_config_path)))


def load_transforms_config(app: AppConfig) -> TransformConfig:
    return TransformConfig.model_validate(load_yaml(Path(app.transforms_config_path)))


def load_features_config(app: AppConfig) -> FeatureConfig:
    return FeatureConfig.model_validate(load_yaml(Path(app.features_config_path)))


def load_model_config(app: AppConfig) -> ModelConfig:
    return ModelConfig.model_validate(load_yaml(Path(app.model_config_path)))


def load_training_config(app: AppConfig) -> TrainingConfig:
    return TrainingConfig.model_validate(load_yaml(Path(app.training_config_path)))


def load_plots_config(app: AppConfig) -> PlotsConfig:
    return PlotsConfig.model_validate(load_yaml(Path(app.plots_config_path)))


def load_full_config(path: Path | None = None) -> RFPipelineConfig:
    """Load ``config.yaml`` and every file it references into one bundle."""
    app = load_app_config(path)
    return RFPipelineConfig(
        app=app,
        dataset=load_dataset_config(app),
        preprocessing=load_preprocessing_config(app),
        synchronization=load_synchronization_config(app),
        transforms=load_transforms_config(app),
        features=load_features_config(app),
        model=load_model_config(app),
        training=load_training_config(app),
        plots=load_plots_config(app),
    )


def resolve_path(path: Path) -> Path:
    """Public helper so other modules can resolve config-relative paths consistently."""
    return _resolve(path)
