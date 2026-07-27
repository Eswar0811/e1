from __future__ import annotations

import pytest
import torch

from experiment3.confidence import batch_rf_confidence, rf_confidence


def test_confidence_equals_max_probability():
    probs = torch.tensor([0.01, 0.986, 0.004])
    c_phi = rf_confidence(probs)
    assert c_phi == pytest.approx(0.986, abs=1e-6)


def test_confidence_for_specific_class():
    probs = torch.tensor([0.7, 0.2, 0.1])
    assert rf_confidence(probs, class_index=1) == pytest.approx(0.2, abs=1e-6)


def test_confidence_bounded_in_unit_interval():
    probs = torch.softmax(torch.randn(10), dim=0)
    c_phi = rf_confidence(probs)
    assert 0.0 <= c_phi <= 1.0


def test_confidence_rejects_non_1d_input():
    with pytest.raises(ValueError):
        rf_confidence(torch.rand(2, 3))


def test_batch_confidence_matches_row_max():
    probs = torch.tensor([[0.1, 0.8, 0.1], [0.6, 0.3, 0.1]])
    confidences = batch_rf_confidence(probs)
    assert confidences == pytest.approx([0.8, 0.6], abs=1e-6)
