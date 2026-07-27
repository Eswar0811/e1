"""Validates experiment4.crypto.experiment2_energy against experiment2's
real, checked-in per-primitive benchmark logs (not synthetic fixtures) --
this is a genuine reuse of experiment2's actual measured data.
"""

from __future__ import annotations

import pytest

from experiment4.crypto.experiment2_energy import (
    NoPrimitiveDataError,
    load_mode_timing,
    load_primitive_stats,
)

_RESULTS_DIR = "experiment2/results"


def test_load_primitive_stats_ascon_has_real_samples():
    stats = load_primitive_stats(_RESULTS_DIR, "ascon")
    assert stats.n > 0
    assert stats.duration_us.mean > 0
    assert stats.energy_uj.mean > 0


def test_ecdh_dominates_ascon_and_puf():
    ecdh = load_primitive_stats(_RESULTS_DIR, "ecdh")
    ascon = load_primitive_stats(_RESULTS_DIR, "ascon")
    puf = load_primitive_stats(_RESULTS_DIR, "puf")
    # ECDH-P256 software keygen+exchange is orders of magnitude slower
    # than a symmetric ASCON op or a raw SRAM read -- real measured data,
    # not an assumption.
    assert ecdh.duration_us.mean > 1000 * ascon.duration_us.mean
    assert ecdh.duration_us.mean > 1000 * puf.duration_us.mean


def test_load_mode_timing_orders_full_above_normal_above_light():
    timing = load_mode_timing(_RESULTS_DIR)
    assert timing["full_s"] > timing["normal_s"] > timing["light_s"] > 0
    # FULL should be dominated by ECDH's real ~223ms/op cost.
    assert timing["full_s"] > 0.1


def test_missing_primitive_raises(tmp_path):
    with pytest.raises(NoPrimitiveDataError):
        load_primitive_stats(tmp_path, "nonexistent_primitive")
