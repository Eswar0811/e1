"""Voltage -> authentication-mode selection.

Same shape as the existing precedents this repo already has for exactly
this decision -- ``firmware/experiment5_sender/experiment5_sender.ino``'s
``selectAuthMode()`` and ``authentication.authentication_engine.resolve_mode()``
-- generalized from a two-way (NORMAL/LOW_ENERGY) split to Experiment 4's
three tiers, with thresholds read from configuration (never hardcoded), per
the brief.
"""

from __future__ import annotations

from dataclasses import dataclass

from experiment4.config import ThresholdConfig
from experiment4.protocol import AuthMode


@dataclass(slots=True)
class ModeSelector:
    """``voltage >= high_threshold`` -> FULL, ``low_threshold <= voltage <
    high_threshold`` -> NORMAL, ``voltage < low_threshold`` -> LIGHT."""

    thresholds: ThresholdConfig

    def select(self, voltage_v: float) -> AuthMode:
        if voltage_v >= self.thresholds.high_threshold:
            return AuthMode.FULL
        if voltage_v >= self.thresholds.low_threshold:
            return AuthMode.NORMAL
        return AuthMode.LIGHT
