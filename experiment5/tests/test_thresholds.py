from __future__ import annotations

import pytest

from experiment1.config import ECCConfig, ECCName
from experiment5.config import ThresholdConfig, ThresholdMethod
from experiment5.models import ThresholdSet
from experiment5.thresholds import ThresholdEngine, VoltageDecisionEngine

_CONFIDENCES = [0.99, 0.98, 0.95, 0.9, 0.85, 0.8, 0.5]
_BERS = [0.01, 0.02, 0.03, 0.05, 0.07, 0.1, 0.2]


@pytest.mark.parametrize("method", [ThresholdMethod.PERCENTILE, ThresholdMethod.GAUSSIAN, ThresholdMethod.MAD])
def test_threshold_engine_produces_valid_bars(method: ThresholdMethod) -> None:
    engine = ThresholdEngine(ThresholdConfig(method=method))
    thresholds = engine.derive(_CONFIDENCES, _BERS, ECCConfig())
    assert 0.0 <= thresholds.rf_threshold_full <= 1.0
    assert 0.0 <= thresholds.rf_threshold_normal <= 1.0
    assert thresholds.ber_threshold_full >= 0.0
    assert thresholds.ber_threshold_normal >= 0.0
    assert thresholds.method == method.value


def test_percentile_full_is_stricter_than_normal() -> None:
    engine = ThresholdEngine(ThresholdConfig(method=ThresholdMethod.PERCENTILE))
    thresholds = engine.derive(_CONFIDENCES, _BERS, ECCConfig())
    # "full" tier requires the median-ish bar (stricter -- higher RF, lower BER)
    # vs. "normal"'s tail-risk bar (looser).
    assert thresholds.rf_threshold_full >= thresholds.rf_threshold_normal
    assert thresholds.ber_threshold_full <= thresholds.ber_threshold_normal


def test_unknown_method_raises() -> None:
    engine = ThresholdEngine(ThresholdConfig())
    # model_construct bypasses validation so an invalid method can reach derive().
    engine.config = ThresholdConfig.model_construct(
        method="bogus",  # type: ignore[arg-type]
        rf_percentile_normal=0.05,
        rf_percentile_full=0.5,
        ber_percentile_normal=0.95,
        ber_percentile_full=0.5,
        gaussian_k_normal=2.0,
        gaussian_k_full=0.5,
        mad_k_normal=2.0,
        mad_k_full=0.5,
    )
    with pytest.raises(ValueError, match="unknown threshold method"):
        engine.derive(_CONFIDENCES, _BERS, ECCConfig())


def test_correction_margin_repetition_code() -> None:
    engine = ThresholdEngine(ThresholdConfig())
    ecc_config = ECCConfig(name=ECCName.REPETITION, repetition_factor=5)
    margin = engine._correction_margin(0.1, ecc_config)
    # repetition_factor=5 corrects up to floor((5-1)/2)/5 = 2/5 = 0.4 errors.
    assert margin == pytest.approx(0.4 - 0.1)


def test_correction_margin_non_repetition_is_nan() -> None:
    engine = ThresholdEngine(ThresholdConfig())
    ecc_config = ECCConfig(name=ECCName.BCH)
    margin = engine._correction_margin(0.1, ecc_config)
    assert margin != margin  # nan


def _thresholds() -> ThresholdSet:
    return ThresholdSet(
        method="percentile",
        rf_threshold_full=0.95,
        rf_threshold_normal=0.8,
        ber_threshold_full=0.02,
        ber_threshold_normal=0.08,
        correction_margin=0.3,
    )


def test_decision_engine_full_when_both_bars_cleared() -> None:
    engine = VoltageDecisionEngine(_thresholds())
    assert engine.decide(5.0, 0.99, 0.01) == "FULL"


def test_decision_engine_normal_when_only_normal_bar_cleared() -> None:
    engine = VoltageDecisionEngine(_thresholds())
    assert engine.decide(4.5, 0.85, 0.05) == "NORMAL"


def test_decision_engine_light_when_neither_bar_cleared() -> None:
    engine = VoltageDecisionEngine(_thresholds())
    assert engine.decide(4.0, 0.5, 0.2) == "LIGHT"


def test_decision_engine_light_when_rf_ok_but_ber_bad() -> None:
    engine = VoltageDecisionEngine(_thresholds())
    assert engine.decide(4.0, 0.99, 0.5) == "LIGHT"
