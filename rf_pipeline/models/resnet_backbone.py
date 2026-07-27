"""ResNet18 backbone (Phase F6, optional) — transfer-learning option via torchvision."""

from __future__ import annotations

import torch
from torch import nn
from torchvision.models import ResNet18_Weights, resnet18


class ResNet18Backbone(nn.Module):
    """torchvision's ResNet18 with the stem conv adapted to ``input_channels`` and a new FC head.

    Replacing ``conv1`` means its ImageNet-pretrained weights don't transfer
    (input channel count differs), but every later layer's pretrained
    weights still do when ``pretrained=True``.
    """

    def __init__(self, input_channels: int, num_classes: int, dropout: float = 0.3, pretrained: bool = False) -> None:
        super().__init__()
        weights = ResNet18_Weights.IMAGENET1K_V1 if pretrained else None
        backbone = resnet18(weights=weights)
        backbone.conv1 = nn.Conv2d(input_channels, 64, kernel_size=7, stride=2, padding=3, bias=False)
        backbone.fc = nn.Identity()
        self.backbone = backbone
        self.classifier = nn.Sequential(
            nn.Dropout(dropout),
            nn.Linear(512, num_classes),
        )

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        features = self.backbone(x)
        return self.classifier(features)
