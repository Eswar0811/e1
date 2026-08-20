from __future__ import annotations

import pandas as pd
import pytest

from e5_integrated.e5_simulation import (
    BROWNOUT_FLOOR_J,
    E_MAX_J,
    ENERGY_TARGET_SOC,
    INITIAL_ENERGY_J,
    LEVELS,
    MIN_RESERVE_FRACTION,
    MIN_RESERVE_J,
    N_SLOTS,
    QUEUE_WEIGHT,
    SUPERCAP_C_F,
    SUPERCAP_VMAX_V,
    SUPERCAP_VMIN_V,
    V_SWEEP,
    MeasuredInputs,
    _soc_of,
    build_energy_costs,
    build_energy_trace,
    build_security_scores,
    gate_g1_energy,
    gate_g2_downgrade,
    load_measured_inputs,
    run_attack_seed_sensitivity,
    run_baseline_simulation,
    run_lyapunov_simulation,
    run_seed_sensitivity,
)


def _measured_stub() -> MeasuredInputs:
    """Unused by run_lyapunov_simulation's decision logic (only energy_costs/
    security_scores drive tier selection) but required positionally -- zeros
    are fine for tests that don't exercise load_measured_inputs itself."""
    return MeasuredInputs(0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0)


@pytest.fixture(scope="module")
def real_inputs():
    """Loads the actual E1/E2/E3 result files and the real NASA POWER
    irradiance trace, matching how e5_simulation.main() itself runs --
    module-scoped since the CSV/energy-trace I/O is shared, read-only, and
    identical across the tests that need it."""
    measured = load_measured_inputs()
    energy_trace = build_energy_trace()
    energy_costs = build_energy_costs(measured)
    security_scores = build_security_scores(measured)
    return measured, energy_trace, energy_costs, security_scores


# ---------------------------------------------------------------------------
# 1. Physical constants
# ---------------------------------------------------------------------------


def test_supercap_energy_bounds():
    assert E_MAX_J == pytest.approx(0.5 * SUPERCAP_C_F * SUPERCAP_VMAX_V**2)
    assert E_MAX_J == pytest.approx(3.645)
    assert BROWNOUT_FLOOR_J == pytest.approx(0.5 * SUPERCAP_C_F * SUPERCAP_VMIN_V**2)
    assert BROWNOUT_FLOOR_J == pytest.approx(0.125)


def test_min_reserve_formula():
    assert MIN_RESERVE_J == pytest.approx(
        BROWNOUT_FLOOR_J + MIN_RESERVE_FRACTION * (E_MAX_J - BROWNOUT_FLOOR_J)
    )
    assert MIN_RESERVE_J == pytest.approx(0.829, abs=1e-3)


# ---------------------------------------------------------------------------
# 2. Q(t) update rule on a toy trace
# ---------------------------------------------------------------------------


def test_lyapunov_queue_update_rule_on_toy_trace():
    """Equal energy costs across L1/L2/L3 decouple level *selection* (always
    picks the highest-security level, since the queue*cost term can't
    differentiate them) from the Q(t) arithmetic under test, so the queue
    trajectory can be predicted purely from the harvest profile and checked
    against the formula Q(t+1) = max(0, Q(t) + queue_weight*(target_soc -
    soc(t)))."""
    n = 3  # number of slots actually checked against hand-derived arithmetic
    trace = pd.DataFrame(
        {
            "timestamp": pd.date_range("2025-01-01", periods=N_SLOTS, freq="min"),
            "harvested_energy_J": [0.0] * N_SLOTS,  # _simulate always runs N_SLOTS steps
        }
    )
    energy_costs = {"L1": 0.1, "L2": 0.1, "L3": 0.1}
    security_scores = {"L1": 0.1, "L2": 0.5, "L3": 1.0}

    result = run_lyapunov_simulation(trace, energy_costs, security_scores, _measured_stub(), v_parameter=1.0, seed=0)

    assert list(result.trace["authentication_level"].iloc[:n]) == ["L3"] * n

    expected_queue = 0.0
    battery = INITIAL_ENERGY_J
    for t in range(n):
        battery = min(E_MAX_J, battery + trace["harvested_energy_J"].iloc[t])
        soc = _soc_of(battery)
        expected_queue = max(0.0, expected_queue + QUEUE_WEIGHT * (ENERGY_TARGET_SOC - soc))
        assert result.trace["lyapunov_queue"].iloc[t] == pytest.approx(expected_queue)
        battery -= energy_costs["L3"]


# ---------------------------------------------------------------------------
# 3. Gate boundary conditions
# ---------------------------------------------------------------------------


def test_gate_g1_energy_boundary():
    battery = MIN_RESERVE_J + 0.05
    cost = 0.05
    assert gate_g1_energy(battery, cost) is True  # exactly at the reserve threshold
    assert gate_g1_energy(battery, cost + 1e-9) is False  # just below it


@pytest.mark.parametrize("chosen", LEVELS)
@pytest.mark.parametrize("floor", LEVELS)
def test_gate_g2_downgrade_all_level_pairs(chosen, floor):
    expected = LEVELS.index(chosen) >= LEVELS.index(floor)
    assert gate_g2_downgrade(chosen, floor) is expected


# ---------------------------------------------------------------------------
# 4. Battery saturation / clipping regression
# ---------------------------------------------------------------------------


def test_battery_clips_to_ceiling_regardless_of_prior_value():
    """Guards the exact mechanism behind the V=0.3/V=0.6 Q(t)-coincidence
    documented in the report: when harvest alone would push the supercap
    past E_MAX_J, the battery is clipped to E_MAX_J -- not the raw
    (possibly much larger) harvested value -- independent of what the
    previous slot's battery level was."""
    trace = pd.DataFrame(
        {
            "timestamp": pd.date_range("2025-01-01", periods=N_SLOTS, freq="min"),
            "harvested_energy_J": [1000.0] * N_SLOTS,  # far larger than E_MAX_J every slot
        }
    )
    energy_costs = {"L1": 0.1, "L2": 0.1, "L3": 0.1}
    security_scores = {"L1": 0.1, "L2": 0.5, "L3": 1.0}

    result = run_lyapunov_simulation(trace, energy_costs, security_scores, _measured_stub(), v_parameter=1.0, seed=0)

    for battery_state in result.trace["battery_state"].iloc[:2]:
        assert battery_state == pytest.approx(E_MAX_J - energy_costs["L3"])


# ---------------------------------------------------------------------------
# 5. Determinism regression
# ---------------------------------------------------------------------------


def test_lyapunov_simulation_deterministic_for_same_seed(real_inputs):
    measured, energy_trace, energy_costs, security_scores = real_inputs
    r1 = run_lyapunov_simulation(energy_trace, energy_costs, security_scores, measured, 0.3, seed=42)
    r2 = run_lyapunov_simulation(energy_trace, energy_costs, security_scores, measured, 0.3, seed=42)
    assert r1.level_counts == r2.level_counts
    assert r1.mean_utility == r2.mean_utility
    assert r1.total_energy_consumed_j == r2.total_energy_consumed_j
    assert r1.g2_overrides == r2.g2_overrides


def test_lyapunov_level_choice_insensitive_to_seed_in_this_regime(real_inputs):
    """Independently established (seed-sensitivity run, 20 seeds): the
    Lyapunov objective never selects L1 at any swept V here, so the
    per-slot critical-packet floor draw never actually changes a tier
    decision -- level_counts should be identical across seeds, not just
    reproducible for a fixed seed."""
    measured, energy_trace, energy_costs, security_scores = real_inputs
    r1 = run_lyapunov_simulation(energy_trace, energy_costs, security_scores, measured, 0.3, seed=1)
    r2 = run_lyapunov_simulation(energy_trace, energy_costs, security_scores, measured, 0.3, seed=2)
    assert r1.level_counts == r2.level_counts


def test_always_l1_g2_overrides_vary_with_seed(real_inputs):
    """The one policy that *is* seed-sensitive: Always-L1's desired tier is
    genuinely overridden by G2 whenever a critical-packet floor (~5% of
    slots) lands, so the override count should differ across seeds while
    staying near the ~5%-of-1440-slots binomial expectation."""
    measured, energy_trace, energy_costs, security_scores = real_inputs
    r1 = run_baseline_simulation(energy_trace, energy_costs, security_scores, "always_l1", seed=1)
    r2 = run_baseline_simulation(energy_trace, energy_costs, security_scores, "always_l1", seed=2)
    assert r1.g2_overrides != r2.g2_overrides
    for overrides in (r1.g2_overrides, r2.g2_overrides):
        assert 30 <= overrides <= 120  # loose bound around Binomial(1440, 0.05)'s mean of 72


# ---------------------------------------------------------------------------
# 6. Seed-sensitivity smoke test
# ---------------------------------------------------------------------------


def test_run_seed_sensitivity_smoke(real_inputs):
    measured, energy_trace, energy_costs, security_scores = real_inputs
    df = run_seed_sensitivity(energy_trace, energy_costs, security_scores, measured, n_seeds=3)

    expected_cols = {
        "policy", "utility_mean", "utility_std", "energy_mean_j", "energy_std_j",
        "min_reserve_mean_j", "min_reserve_std_j", "max_brownouts", "n_seeds",
    }
    assert expected_cols.issubset(df.columns)
    assert len(df) == len(V_SWEEP) + 3  # one row per swept V, plus the three baselines
    assert set(df["n_seeds"]) == {3}


def test_run_attack_seed_sensitivity_smoke(real_inputs):
    measured, _, _, _ = real_inputs
    df = run_attack_seed_sensitivity(measured, n_seeds=3)

    expected_cols = {"attack", "success_rate_mean", "success_rate_std", "success_rate_min", "success_rate_max", "n_seeds"}
    assert expected_cols.issubset(df.columns)
    assert len(df) == 3  # RF Spoofing, PUF Cloning, Energy Manipulation
    assert set(df["n_seeds"]) == {3}
