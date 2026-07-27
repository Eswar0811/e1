from __future__ import annotations

import pytest
import torch

from rf_pipeline.config.schema import DeviceName, ModelArchitecture
from rf_pipeline.models.base import count_parameters, resolve_device
from rf_pipeline.models.factory import create_model


@pytest.mark.parametrize("architecture", list(ModelArchitecture))
@pytest.mark.parametrize("input_channels,height,width", [(1, 32, 32), (2, 1, 512)])
def test_every_architecture_forward_pass(architecture, input_channels, height, width, model_config):
    config = model_config.model_copy(update={"architecture": architecture, "input_channels": input_channels})
    model = create_model(config)
    model.eval()
    x = torch.randn(2, input_channels, height, width)
    with torch.no_grad():
        y = model(x)
    assert y.shape == (2, config.num_classes)


def test_lightweight_cnn_has_fewer_parameters_than_baseline(model_config):
    from rf_pipeline.config.schema import ModelArchitecture as MA

    baseline = create_model(model_config.model_copy(update={"architecture": MA.BASELINE_CNN}))
    lightweight = create_model(model_config.model_copy(update={"architecture": MA.LIGHTWEIGHT_CNN}))
    assert count_parameters(lightweight) < count_parameters(baseline)


def test_resolve_device_cpu_and_cuda_explicit():
    assert resolve_device(DeviceName.CPU) == torch.device("cpu")
    assert resolve_device(DeviceName.AUTO) == torch.device("cuda" if torch.cuda.is_available() else "cpu")


def test_unknown_architecture_raises(model_config):
    config = model_config.model_copy()
    object.__setattr__(config, "architecture", "not-a-model")
    with pytest.raises(ValueError):
        create_model(config)
