"""End-to-end smoke test: the real Sender -> Gateway -> Fog pipeline driven
by a synthetic battery/harvest state, exercising real ASCON/ECDH/PUF -- no
mocks. Mirrors ``experiment4/tests/test_runner.py``'s style.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from experiment4.crypto.experiment2_energy import load_mode_energy, load_mode_timing
from experiment4.sim24h.models import SIM24H_CSV_FIELDS
from experiment4.sim24h.simulator import run_simulation

_RESULTS_DIR = "experiment2/results"


@pytest.fixture
def mode_timing_and_energy():
    return load_mode_timing(_RESULTS_DIR), load_mode_energy(_RESULTS_DIR)


def test_simulation_writes_one_row_per_step(small_config, mode_timing_and_energy, tmp_path: Path):
    mode_timing_s, mode_energy_uj = mode_timing_and_energy
    out = tmp_path / "packet_log.csv"
    run_simulation(small_config, small_config.sim24h, mode_timing_s, mode_energy_uj, results_path=out, max_steps=24)

    df = pd.read_csv(out)
    assert len(df) == 24
    assert list(df.columns) == list(SIM24H_CSV_FIELDS)
    assert set(df["Node"]) <= set(small_config.run.node_ids)


def test_simulation_round_robins_nodes(small_config, mode_timing_and_energy, tmp_path: Path):
    mode_timing_s, mode_energy_uj = mode_timing_and_energy
    out = tmp_path / "packet_log.csv"
    run_simulation(small_config, small_config.sim24h, mode_timing_s, mode_energy_uj, results_path=out, max_steps=9)

    df = pd.read_csv(out)
    assert list(df["Node"]) == [1, 2, 3, 1, 2, 3, 1, 2, 3]


def test_simulation_visits_all_three_modes_over_a_full_day(small_config, mode_timing_and_energy, tmp_path: Path):
    mode_timing_s, mode_energy_uj = mode_timing_and_energy
    out = tmp_path / "packet_log.csv"
    run_simulation(small_config, small_config.sim24h, mode_timing_s, mode_energy_uj, results_path=out)

    df = pd.read_csv(out)
    assert len(df) == 1440
    assert set(df["Mode"]) == {"FULL", "NORMAL", "LIGHT"}


def test_brownout_forces_success_false_and_zero_energy(small_config, mode_timing_and_energy, tmp_path: Path):
    # Starve the storage device to (near-)empty so the very first FULL-mode
    # packet cannot be delivered -- exercises the brownout branch for real.
    supercap = small_config.sim24h.storage.supercapacitor
    supercap.initial_voltage_v = supercap.min_voltage_v
    supercap.capacitance_f = 1e-6
    mode_timing_s, mode_energy_uj = mode_timing_and_energy
    out = tmp_path / "packet_log.csv"
    run_simulation(small_config, small_config.sim24h, mode_timing_s, mode_energy_uj, results_path=out, max_steps=3)

    df = pd.read_csv(out)
    brownouts = df[df["Reason"] == "battery_brownout"]
    assert len(brownouts) >= 1
    assert (brownouts["Success"] == 0).all()
    assert (brownouts["Energy_uJ"] == 0.0).all()
