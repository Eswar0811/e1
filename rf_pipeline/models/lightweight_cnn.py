"""Lightweight CNN (Phase F6) — depthwise-separable conv stack for fast iteration / edge inference."""

from __future__ import annotations

import torch
from torch import nn


def _depthwise_separable_block(in_channels: int, out_channels: int) -> nn.Sequential:
    return nn.Sequential(
        # Depthwise: one filter per input channel, stride-2 downsample.
        nn.Conv2d(in_channels, in_channels, kernel_size=3, stride=2, padding=1, groups=in_channels, bias=False),
        nn.BatchNorm2d(in_channels),
        nn.ReLU(inplace=True),
        # Pointwise: mix channels back up to out_channels.
        nn.Conv2d(in_channels, out_channels, kernel_size=1, bias=False),
        nn.BatchNorm2d(out_channels),
        nn.ReLU(inplace=True),
    )


class LightweightCNN(nn.Module):
    """Three depthwise-separable blocks (channels 16/32/64) — a fraction of BaselineCNN's parameters."""

    def __init__(self, input_channels: int, num_classes: int, dropout: float = 0.3) -> None:
        super().__init__()
        # Depthwise convs need groups == in_channels, so the stem lifts to a
        # fixed channel count first (raw input_channels is 1 or 2, too small to depth-split further).
        stem_channels = 16
        self.stem = nn.Sequential(
            nn.Conv2d(input_channels, stem_channels, kernel_size=3, stride=1, padding=1, bias=False),
            nn.BatchNorm2d(stem_channels),
            nn.ReLU(inplace=True),
        )
        self.features = nn.Sequential(
            _depthwise_separable_block(stem_channels, 32),
            _depthwise_separable_block(32, 64),
        )
        self.pool = nn.AdaptiveAvgPool2d(1)
        self.classifier = nn.Sequential(
            nn.Flatten(),
            nn.Dropout(dropout),
            nn.Linear(64, num_classes),
        )

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        x = self.stem(x)
        x = self.features(x)
        x = self.pool(x)
        return self.classifier(x)
