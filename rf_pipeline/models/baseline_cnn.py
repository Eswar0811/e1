"""Baseline CNN (Phase F6) — straightforward stride-2 conv stack, no exotic tricks.

Uses strided convolutions instead of ``MaxPool2d`` for downsampling so it
never collapses a size-1 spatial dimension to zero (relevant for the
``raw_iq`` feature, whose height dimension is 1 — see
``rf_pipeline/features/raw_iq.py``). ``AdaptiveAvgPool2d(1)`` before the
classifier head means it accepts any ``(channels, H, W)`` input shape.
"""

from __future__ import annotations

import torch
from torch import nn


def _conv_block(in_channels: int, out_channels: int) -> nn.Sequential:
    return nn.Sequential(
        nn.Conv2d(in_channels, out_channels, kernel_size=3, stride=2, padding=1, bias=False),
        nn.BatchNorm2d(out_channels),
        nn.ReLU(inplace=True),
    )


class BaselineCNN(nn.Module):
    """Four stride-2 conv blocks (channels 32/64/128/256) + global average pool + linear head."""

    def __init__(self, input_channels: int, num_classes: int, dropout: float = 0.3) -> None:
        super().__init__()
        channels = (32, 64, 128, 256)
        blocks = []
        in_ch = input_channels
        for out_ch in channels:
            blocks.append(_conv_block(in_ch, out_ch))
            in_ch = out_ch
        self.features = nn.Sequential(*blocks)
        self.pool = nn.AdaptiveAvgPool2d(1)
        self.classifier = nn.Sequential(
            nn.Flatten(),
            nn.Dropout(dropout),
            nn.Linear(channels[-1], num_classes),
        )

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        x = self.features(x)
        x = self.pool(x)
        return self.classifier(x)
