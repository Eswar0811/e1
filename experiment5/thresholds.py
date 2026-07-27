"""Experiment 5 -- automatic threshold derivation and the adaptive
authentication decision policy.

Never hardcodes a threshold: every bar in :class:`~experiment5.models.ThresholdSet`
is derived from the observed RF-confidence/BER distributions via one of
three configurable statistical methods (percentile / Gaussian / MAD).
"""

from __future__ import annotations

import logging

import numpy as np
from scipy import stats as scipy_stats

from experiment1.config import ECCConfig
from experiment5.config import ThresholdConfig, ThresholdMethod
from experiment5.models import ThresholdSet

logger = logging.getLogger(__name__)


class ThresholdEngine:
    """Derives :class:`~experiment5.models.ThresholdSet` from a pooled set
    of RF-confidence and BER observations across every tested voltage."""

    def __init__(self, config: ThresholdConfig) -> None:
        self.config = config

    def derive(self, confidences: list[float], bers: list[float], ecc_config: ECCConfig) -> ThresholdSet:
        confidence_arr = np.asarray(confidences, dtype=np.float64)
        ber_arr = np.asarray(bers, dtype=np.float64)

        if self.config.method == ThresholdMethod.PERCENTILE:
            rf_full, rf_normal, ber_full, ber_normal = self._percentile_bars(confidence_arr, ber_arr)
        elif self.config.method == ThresholdMethod.GAUSSIAN:
            rf_full, rf_normal, ber_full, ber_normal = self._gaussian_bars(confidence_arr, ber_arr)
        elif self.config.method == ThresholdMethod.MAD:
            rf_full, rf_normal, ber_full, ber_normal = self._mad_bars(confidence_arr, ber_arr)
        else:
            raise ValueError(f"unknown threshold method {self.config.method!r}")

        rf_full = float(np.clip(rf_full, 0.0, 1.0))
        rf_normal = float(np.clip(rf_normal, 0.0, 1.0))
        ber_full = float(max(0.0, ber_full))
        ber_normal = float(max(0.0, ber_normal))

        return ThresholdSet(
            method=self.config.method.value,
            rf_threshold_full=rf_full,
            rf_threshold_normal=rf_normal,
            ber_threshold_full=ber_full,
            ber_threshold_normal=ber_normal,
            correction_margin=self._correction_margin(ber_normal, ecc_config),
        )

    def _percentile_bars(self, confidence_arr: np.ndarray, ber_arr: np.ndarray) -> tuple[float, float, float, float]:
        rf_full = float(np.percentile(confidence_arr, self.config.rf_percentile_full * 100))
        rf_normal = float(np.percentile(confidence_arr, self.config.rf_percentile_normal * 100))
        ber_full = float(np.percentile(ber_arr, self.config.ber_percentile_full * 100))
        ber_normal = float(np.percentile(ber_arr, self.config.ber_percentile_normal * 100))
        return rf_full, rf_normal, ber_full, ber_normal

    def _gaussian_bars(self, confidence_arr: np.ndarray, ber_arr: np.ndarray) -> tuple[float, float, float, float]:
        rf_mean = float(np.mean(confidence_arr))
        rf_std = float(np.std(confidence_arr, ddof=1)) if confidence_arr.size > 1 else 0.0
        ber_mean = float(np.mean(ber_arr))
        ber_std = float(np.std(ber_arr, ddof=1)) if ber_arr.size > 1 else 0.0
        rf_full = rf_mean - self.config.gaussian_k_full * rf_std
        rf_normal = rf_mean - self.config.gaussian_k_normal * rf_std
        ber_full = ber_mean + self.config.gaussian_k_full * ber_std
        ber_normal = ber_mean + self.config.gaussian_k_normal * ber_std
        return rf_full, rf_normal, ber_full, ber_normal

    def _mad_bars(self, confidence_arr: np.ndarray, ber_arr: np.ndarray) -> tuple[float, float, float, float]:
        rf_median = float(np.median(confidence_arr))
        rf_mad = (
            float(scipy_stats.median_abs_deviation(confidence_arr, scale="normal")) if confidence_arr.size > 1 else 0.0
        )
        ber_median = float(np.median(ber_arr))
        ber_mad = float(scipy_stats.median_abs_deviation(ber_arr, scale="normal")) if ber_arr.size > 1 else 0.0
        rf_full = rf_median - self.config.mad_k_full * rf_mad
        rf_normal = rf_median - self.config.mad_k_normal * rf_mad
        ber_full = ber_median + self.config.mad_k_full * ber_mad
        ber_normal = ber_median + self.config.mad_k_normal * ber_mad
        return rf_full, rf_normal, ber_full, ber_normal

    @staticmethod
    def _correction_margin(ber_threshold_normal: float, ecc_config: ECCConfig) -> float:
        """Headroom between the ECC's theoretical bit-error correction
        limit and the derived "normal" BER bar. Positive means the code
        can still correct the observed error rate with margin to spare.

        Only meaningful for the repetition code (a real, working backend);
        BCH/Reed-Solomon are documented placeholders in
        ``puf_simulation.helper_data.ecc`` with no decode() to reason
        about yet, so this returns ``nan`` for those rather than guessing.
        """
        name = getattr(ecc_config, "name", None)
        name_value = getattr(name, "value", name)
        if name_value != "repetition":
            logger.info(
                "correction_margin is only defined for the repetition ECC (got %r) -- returning nan", name_value
            )
            return float("nan")
        n = ecc_config.repetition_factor
        if n <= 0:
            return float("nan")
        correction_capacity = ((n - 1) // 2) / n
        return correction_capacity - ber_threshold_normal


class VoltageDecisionEngine:
    """Adaptive authentication policy: FULL / NORMAL / LIGHT from voltage,
    RF confidence, and PUF BER, using :class:`~experiment5.models.ThresholdSet`'s
    two-tier bars (mirrors ``authentication.config.ConfidenceThresholdConfig``'s
    tiered-confidence convention, generalized to also gate on BER)."""

    def __init__(self, thresholds: ThresholdSet) -> None:
        self.thresholds = thresholds

    def decide(self, voltage_v: float, rf_confidence: float, ber: float) -> str:
        """Voltage is accepted for future policy extensions (e.g. a hard
        voltage floor) but the default policy gates purely on the
        RF-confidence/BER bars themselves, since those are what actually
        determine whether authentication can succeed."""
        del voltage_v  # not used by the default policy; kept for interface stability
        if rf_confidence >= self.thresholds.rf_threshold_full and ber <= self.thresholds.ber_threshold_full:
            return "FULL"
        if rf_confidence >= self.thresholds.rf_threshold_normal and ber <= self.thresholds.ber_threshold_normal:
            return "NORMAL"
        return "LIGHT"
