from __future__ import annotations

import numpy as np
import pytest

from puf_simulation.config.schema import ReliabilityThresholds
from puf_simulation.core.models import ReliabilityClass
from puf_simulation.enrollment.reliability import ReliabilityAnalyzer, class_counts


def test_unanimous_boots_yield_full_confidence_and_zero_entropy():
    boots = np.tile(np.array([1, 0, 1, 1, 0], dtype=np.uint8), (10, 1))
    stats = ReliabilityAnalyzer(ReliabilityThresholds()).analyze(boots)
    assert (stats.confidence == 1.0).all()
    assert (stats.entropy < 1e-6).all()
    assert (stats.majority_bit == boots[0]).all()
    assert (stats.reliability_class == ReliabilityClass.HIGHLY_RELIABLE).all()


def test_evenly_split_boots_are_low_reliability():
    boots = np.array([[1, 0]] * 5 + [[0, 1]] * 5, dtype=np.uint8)
    stats = ReliabilityAnalyzer(ReliabilityThresholds()).analyze(boots)
    assert (stats.confidence == 0.5).all()
    assert (stats.entropy > 0.99).all()
    assert (stats.reliability_class == ReliabilityClass.DISCARDED).all()


def test_classification_bands_are_monotonic_with_score():
    thresholds = ReliabilityThresholds(highly_reliable=0.98, reliable=0.90, weak=0.75, discard_below=0.60)
    analyzer = ReliabilityAnalyzer(thresholds)
    scores = np.array([0.99, 0.95, 0.80, 0.65, 0.30])
    classes = analyzer._classify(scores)
    assert list(classes) == [
        ReliabilityClass.HIGHLY_RELIABLE,
        ReliabilityClass.RELIABLE,
        ReliabilityClass.WEAK,
        ReliabilityClass.UNSTABLE,
        ReliabilityClass.DISCARDED,
    ]


def test_analyze_requires_at_least_two_boots():
    with pytest.raises(ValueError):
        ReliabilityAnalyzer(ReliabilityThresholds()).analyze(np.array([[1, 0, 1]], dtype=np.uint8))


def test_class_counts_sums_to_total_cells():
    classes = np.array([ReliabilityClass.HIGHLY_RELIABLE, ReliabilityClass.HIGHLY_RELIABLE, ReliabilityClass.WEAK])
    counts = class_counts(classes)
    assert sum(counts.values()) == 3
    assert counts[str(ReliabilityClass.HIGHLY_RELIABLE)] == 2
