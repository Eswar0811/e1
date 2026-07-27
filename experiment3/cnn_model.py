"""Phase G2 -- CNN architecture for RF fingerprint classification.

Repeated Conv -> BatchNorm -> ReLU -> MaxPool blocks, followed by global
average pooling and a fully connected classifier head. ``forward`` returns
raw logits (CrossEntropyLoss applies log-softmax internally); use
``predict_proba`` to get softmax class probabilities for inference.
"""

from __future__ import annotations

import torch
import torch.nn as nn
import torch.nn.functional as F


class ConvBlock(nn.Module):
    def __init__(self, in_channels: int, out_channels: int):
        super().__init__()
        self.conv = nn.Conv2d(in_channels, out_channels, kernel_size=3, padding=1)
        self.bn = nn.BatchNorm2d(out_channels)
        self.pool = nn.MaxPool2d(2)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        x = self.conv(x)
        x = self.bn(x)
        x = F.relu(x)
        x = self.pool(x)
        return x


class RFFingerprintCNN(nn.Module):
    """Configurable Conv/BN/ReLU/MaxPool CNN with GAP + FC head.

    Args:
        num_classes: number of output classes (default 3, one per LoRa node).
        in_channels: 1 for grayscale spectrograms, 3 for RGB.
        conv_channels: output channels of each conv block, in order.
        fc_hidden: hidden width of the fully connected layer.
        dropout: dropout probability before the final linear layer.
    """

    def __init__(
        self,
        num_classes: int = 3,
        in_channels: int = 1,
        conv_channels: list[int] | None = None,
        fc_hidden: int = 256,
        dropout: float = 0.5,
    ):
        super().__init__()
        conv_channels = conv_channels or [32, 64, 128]

        blocks = []
        prev = in_channels
        for out_ch in conv_channels:
            blocks.append(ConvBlock(prev, out_ch))
            prev = out_ch
        self.features = nn.Sequential(*blocks)

        self.gap = nn.AdaptiveAvgPool2d((1, 1))
        self.classifier = nn.Sequential(
            nn.Flatten(),
            nn.Linear(prev, fc_hidden),
            nn.ReLU(),
            nn.Dropout(dropout),
            nn.Linear(fc_hidden, num_classes),
        )

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        x = self.features(x)
        x = self.gap(x)
        x = self.classifier(x)
        return x

    def embed(self, x: torch.Tensor) -> torch.Tensor:
        """Return the pooled feature vector before the classifier head (for t-SNE)."""
        x = self.features(x)
        x = self.gap(x)
        return torch.flatten(x, 1)

    @torch.no_grad()
    def predict_proba(self, x: torch.Tensor) -> torch.Tensor:
        logits = self.forward(x)
        return F.softmax(logits, dim=1)


def build_model(config: dict) -> RFFingerprintCNN:
    """Construct an RFFingerprintCNN from a training-config dict."""
    model_cfg = config.get("model", {})
    return RFFingerprintCNN(
        num_classes=config.get("num_classes", 3),
        in_channels=model_cfg.get("in_channels", 1),
        conv_channels=model_cfg.get("conv_channels", [32, 64, 128]),
        fc_hidden=model_cfg.get("fc_hidden", 256),
        dropout=model_cfg.get("dropout", 0.5),
    )


if __name__ == "__main__":
    model = RFFingerprintCNN(num_classes=3)
    x = torch.randn(2, 1, 128, 128)
    y = model(x)
    print(model)
    print("Input shape :", x.shape)
    print("Output shape:", y.shape)
