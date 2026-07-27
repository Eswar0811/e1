from __future__ import annotations

import torch

from experiment3.cnn_model import RFFingerprintCNN, build_model


def test_forward_pass_default_shape():
    model = RFFingerprintCNN(num_classes=3)
    x = torch.randn(4, 1, 128, 128)
    y = model(x)
    assert y.shape == (4, 3)


def test_forward_pass_configurable_classes_and_channels():
    model = RFFingerprintCNN(num_classes=5, in_channels=3, conv_channels=[8, 16], fc_hidden=32)
    x = torch.randn(2, 3, 64, 64)
    y = model(x)
    assert y.shape == (2, 5)


def test_predict_proba_sums_to_one():
    model = RFFingerprintCNN(num_classes=3)
    model.eval()
    x = torch.randn(3, 1, 128, 128)
    probs = model.predict_proba(x)
    assert probs.shape == (3, 3)
    sums = probs.sum(dim=1)
    assert torch.allclose(sums, torch.ones(3), atol=1e-5)
    assert (probs >= 0).all() and (probs <= 1).all()


def test_embed_returns_flat_feature_vector():
    model = RFFingerprintCNN(num_classes=3, conv_channels=[8, 16, 32])
    x = torch.randn(2, 1, 128, 128)
    features = model.embed(x)
    assert features.shape == (2, 32)


def test_build_model_from_config():
    config = {"num_classes": 3, "model": {"in_channels": 1, "conv_channels": [16, 32], "fc_hidden": 64, "dropout": 0.3}}
    model = build_model(config)
    x = torch.randn(1, 1, 128, 128)
    y = model(x)
    assert y.shape == (1, 3)
