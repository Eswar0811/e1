"""End-to-end smoke test: Sender -> Gateway -> Fog -> Gateway -> Sender for
a handful of packets per mode, exercising real ASCON/ECDH/PUF -- no mocks.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from experiment4 import analysis
from experiment4.config import load_experiment4_config
from experiment4.runner import run_experiment


@pytest.fixture
def small_config(tmp_path: Path):
    cfg = load_experiment4_config()
    cfg.run.packets_per_mode = 6
    cfg.run.node_ids = [1]
    cfg.puf.synthetic.memory_size_bytes = 256
    cfg.puf.enrollment.boot_count = 8
    cfg.puf.ecc.secret_length_bits = 64
    cfg.output.csv_directory = str(tmp_path)
    return cfg


def test_run_produces_all_three_modes(small_config):
    results_csv = run_experiment(small_config)
    df = pd.read_csv(results_csv)
    assert set(df["Mode"]) == {"FULL", "NORMAL", "LIGHT"}
    assert (df["Mode"] == "FULL").sum() == small_config.run.packets_per_mode
    assert (df["Mode"] == "NORMAL").sum() == small_config.run.packets_per_mode
    assert (df["Mode"] == "LIGHT").sum() == small_config.run.packets_per_mode


def test_run_has_high_success_rate_without_tampering(small_config):
    small_config.channel.forged_tag_probability = 0.0
    small_config.channel.replay_probability = 0.0
    results_csv = run_experiment(small_config)
    df = pd.read_csv(results_csv)
    assert df["Success"].mean() == 1.0


def test_analysis_shows_full_normal_resist_tampering_light_does_not(small_config):
    small_config.channel.forged_tag_probability = 1.0  # tamper every packet
    results_csv = run_experiment(small_config)
    summary_csv = results_csv.parent / "summary.csv"
    summaries = analysis.analyze(results_csv, summary_csv)
    by_mode = {s.mode: s for s in summaries}

    assert by_mode["FULL"].false_acceptance_rate == 0.0
    assert by_mode["NORMAL"].false_acceptance_rate == 0.0
    assert by_mode["LIGHT"].false_acceptance_rate == 1.0  # no crypto -> no tamper detection, by design
