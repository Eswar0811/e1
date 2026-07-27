"""Shared model utilities (Phase F6).

``torch`` is a required import here (unlike ``rf_pipeline.datasets.dataset``,
which guards it) since nothing in this subpackage is usable without it —
importing ``rf_pipeline.models`` at all implies torch is installed
(``pip install -e '.[rf]'``).
"""

from __future__ import annotations

import torch

from rf_pipeline.config.schema import DeviceName


def resolve_device(device: DeviceName) -> torch.device:
    if device == DeviceName.CPU:
        return torch.device("cpu")
    if device == DeviceName.CUDA:
        return torch.device("cuda")
    return torch.device("cuda" if torch.cuda.is_available() else "cpu")


def count_parameters(model: torch.nn.Module) -> int:
    return sum(p.numel() for p in model.parameters() if p.requires_grad)
