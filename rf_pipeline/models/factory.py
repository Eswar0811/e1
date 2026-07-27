"""Builds the active CNN architecture from configuration (Phase F6)."""

from __future__ import annotations

from torch import nn

from rf_pipeline.config.schema import ModelArchitecture, ModelConfig
from rf_pipeline.models.baseline_cnn import BaselineCNN
from rf_pipeline.models.lightweight_cnn import LightweightCNN
from rf_pipeline.models.resnet_backbone import ResNet18Backbone


def create_model(config: ModelConfig) -> nn.Module:
    if config.architecture == ModelArchitecture.BASELINE_CNN:
        return BaselineCNN(config.input_channels, config.num_classes, config.dropout)
    if config.architecture == ModelArchitecture.LIGHTWEIGHT_CNN:
        return LightweightCNN(config.input_channels, config.num_classes, config.dropout)
    if config.architecture == ModelArchitecture.RESNET18:
        return ResNet18Backbone(config.input_channels, config.num_classes, config.dropout, config.pretrained_backbone)
    raise ValueError(f"unknown model architecture {config.architecture!r}")
