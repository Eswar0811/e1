"""Tests for the replay-attack burst evaluation (experiment4/replay_eval.py)
-- real ASCON/ECDH/PUF and the real, unmodified
fog.replay.protection.ReplayProtector, no mocks. Mirrors
experiment4/tests/test_runner.py's style/fixture shape.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from experiment4 import replay_eval
from experiment4.analysis_full import run_full_analysis
from experiment4.config import load_experiment4_config


@pytest.fixture
def small_config():
    cfg = load_experiment4_config()
    cfg.run.node_ids = [1]
    cfg.puf.synthetic.memory_size_bytes = 256
    cfg.puf.enrollment.boot_count = 8
    cfg.puf.ecc.secret_length_bits = 64
    return cfg


@pytest.fixture
def replay_log(small_config, tmp_path: Path) -> pd.DataFrame:
    path = replay_eval.run_replay_burst_evaluation(small_config, results_path=tmp_path / "replay_log.csv")
    return pd.read_csv(path)


def test_burst_produces_one_original_and_burst_size_replays_per_trial(replay_log):
    for mode in ("FULL", "NORMAL", "LIGHT"):
        for burst_size in replay_eval.BURST_SIZES:
            group = replay_log[(replay_log["Mode"] == mode) & (replay_log["BurstSize"] == burst_size)]
            assert group["IsOriginal"].sum() == 1
            assert (~group["IsOriginal"].astype(bool)).sum() == burst_size


def test_total_row_count_matches_9_trials(replay_log):
    n_originals = 3 * 3  # 3 modes x 3 burst sizes
    n_replays = 3 * sum(replay_eval.BURST_SIZES)
    assert len(replay_log) == n_originals + n_replays


def test_originals_are_authenticated(replay_log):
    originals = replay_log[replay_log["IsOriginal"].astype(bool)]
    assert (originals["FogDecision"] == "AUTH_SUCCESS").all()


def test_every_replay_is_detected_in_every_mode(replay_log):
    replays = replay_log[~replay_log["IsOriginal"].astype(bool)]
    assert (replays["FogDecision"] == "AUTH_REPLAY").all()
    assert replays["ReplayDetected"].astype(bool).all()


def test_replayed_bytes_preserve_original_sequence_number(replay_log):
    for original_id, group in replay_log.groupby("OriginalPacketID"):
        assert group["SequenceNumber"].nunique() == 1  # identical across the whole trial


def test_compute_replay_statistics_matches_perfect_detection(replay_log):
    stats = replay_eval.compute_replay_statistics(replay_log)
    assert stats["Replay Attempts"] == 3 * sum(replay_eval.BURST_SIZES)
    assert stats["Replay Detected"] == stats["Replay Attempts"]
    assert stats["Replay Missed"] == 0
    assert stats["Detection Rate (%)"] == 100.0
    assert stats["False Accept Rate (%)"] == 0.0
    assert stats["False Reject Rate (%)"] == 0.0


def test_compute_replay_by_mode_covers_all_three_modes(replay_log):
    by_mode = replay_eval.compute_replay_by_mode(replay_log)
    assert set(by_mode["Mode"]) == {"FULL", "NORMAL", "LIGHT"}
    assert (by_mode["Detection %"] == 100.0).all()


def test_confusion_matrix_is_diagonal_under_perfect_detection(replay_log):
    matrix = replay_eval.compute_replay_confusion_matrix(replay_log)
    assert matrix.loc["Original", "Rejected"] == 0
    assert matrix.loc["Replay", "Accepted"] == 0
    assert matrix.loc["Original", "Accepted"] == 9
    assert matrix.loc["Replay", "Rejected"] == 3 * sum(replay_eval.BURST_SIZES)


def test_full_analysis_produces_replay_artifacts_and_report_section(small_config, tmp_path: Path):
    small_config.run.packets_per_mode = 4
    artifacts = run_full_analysis(small_config, output_dir=tmp_path)

    replay_artifacts = artifacts.replay_evaluation
    assert replay_artifacts.replay_log_csv.exists()
    assert replay_artifacts.table_replay_statistics_csv.exists()
    assert replay_artifacts.table_replay_by_mode_csv.exists()
    assert replay_artifacts.table_replay_performance_csv.exists()
    assert len(replay_artifacts.plot_paths) == 5 * 2  # png + pdf
    for path in replay_artifacts.plot_paths:
        assert path.exists()

    report_text = artifacts.report_md.read_text(encoding="utf-8")
    assert "## Replay Attack Evaluation" in report_text
    assert "No hardware replay testing was performed" in report_text
    assert replay_artifacts.stats["Detection Rate (%)"] == 100.0
