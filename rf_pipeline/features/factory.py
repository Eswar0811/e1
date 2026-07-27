"""Builds the active :class:`~rf_pipeline.features.base.FeatureExtractor` from configuration (Phase F5)."""

from __future__ import annotations

from rf_pipeline.config.schema import FeatureConfig, FeatureKind, SpectrogramMode, TransformConfig
from rf_pipeline.features.base import FeatureExtractor
from rf_pipeline.features.raw_iq import RawIQFeatureExtractor
from rf_pipeline.features.spectrogram_feature import LogSpectrogramFeatureExtractor, SpectrogramFeatureExtractor
from rf_pipeline.features.statistical import StatisticalFeatureExtractor


def create_feature_extractor(feature_config: FeatureConfig, transform_config: TransformConfig) -> FeatureExtractor:
    if feature_config.kind == FeatureKind.RAW_IQ:
        return RawIQFeatureExtractor(feature_config)
    if feature_config.kind == FeatureKind.SPECTROGRAM:
        return SpectrogramFeatureExtractor(feature_config, transform_config, mode=SpectrogramMode.MAGNITUDE)
    if feature_config.kind == FeatureKind.LOG_SPECTROGRAM:
        return LogSpectrogramFeatureExtractor(feature_config, transform_config)
    if feature_config.kind == FeatureKind.STATISTICAL:
        return StatisticalFeatureExtractor(feature_config)
    raise ValueError(f"unknown feature kind {feature_config.kind!r}")
