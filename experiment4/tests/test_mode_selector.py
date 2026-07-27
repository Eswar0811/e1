from __future__ import annotations

from experiment4.config import ThresholdConfig
from experiment4.mode_selector import ModeSelector
from experiment4.protocol import AuthMode


def test_selects_full_at_or_above_high_threshold():
    selector = ModeSelector(ThresholdConfig(low_threshold=3.40, high_threshold=4.20))
    assert selector.select(4.20) is AuthMode.FULL
    assert selector.select(4.50) is AuthMode.FULL


def test_selects_normal_between_thresholds():
    selector = ModeSelector(ThresholdConfig(low_threshold=3.40, high_threshold=4.20))
    assert selector.select(3.40) is AuthMode.NORMAL
    assert selector.select(3.80) is AuthMode.NORMAL
    assert selector.select(4.199) is AuthMode.NORMAL


def test_selects_light_below_low_threshold():
    selector = ModeSelector(ThresholdConfig(low_threshold=3.40, high_threshold=4.20))
    assert selector.select(3.39) is AuthMode.LIGHT
    assert selector.select(2.0) is AuthMode.LIGHT
