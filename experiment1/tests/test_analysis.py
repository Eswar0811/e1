from __future__ import annotations

from pathlib import Path

import pytest

from experiment1 import analysis as analysis_mod
from experiment1.capture import SRAMCapture
from experiment1.config import ECCConfig, ECCName, Experiment1Config, OutputConfig, SimulationConfig


def _config(tmp_path: Path, *, boards: list[str] | None = None, captures_per_board: int = 12) -> Experiment1Config:
    return Experiment1Config(
        boards=boards if boards is not None else ["node01", "node02"],
        captures_per_board=captures_per_board,
        bit_length=2048,
        simulation=SimulationConfig(enabled=True, seed=5),
        ecc=ECCConfig(name=ECCName.REPETITION, repetition_factor=5, secret_length_bits=16),
        output=OutputConfig(
            output_dir=str(tmp_path / "results"),
            raw_dir=str(tmp_path / "raw"),
            plots_dir=str(tmp_path / "results" / "plots"),
        ),
    )


@pytest.fixture
def captured(tmp_path: Path) -> Experiment1Config:
    cfg = _config(tmp_path)
    SRAMCapture(cfg).capture_all()
    return cfg


def test_load_board_captures_missing_raises(tmp_path: Path) -> None:
    cfg = _config(tmp_path)
    with pytest.raises(FileNotFoundError):
        analysis_mod.load_board_captures(cfg, "node01")


def test_load_board_captures_roundtrip(captured: Experiment1Config) -> None:
    captures = analysis_mod.load_board_captures(captured, "node01")
    assert len(captures) == captured.captures_per_board
    assert all(c.num_bits == captured.bit_length for c in captures)
    assert [c.metadata.capture_index for c in captures] == sorted(c.metadata.capture_index for c in captures)


def test_enroll_board_writes_files(captured: Experiment1Config, tmp_path: Path) -> None:
    enrollment, helper, reference_key = analysis_mod.enroll_board(captured, "node01")
    assert enrollment.metadata.board == "node01"
    assert helper.board == "node01"
    assert len(reference_key) == captured.key_derivation.key_length_bits // 8

    board_dir = tmp_path / "results" / "node01"
    assert (board_dir / "reference.bin").exists()
    assert (board_dir / "reference.csv").exists()
    assert (board_dir / "helper_data.json").exists()
    assert (board_dir / "reference_key.hex").exists()


def test_reconstruct_board_writes_csv(captured: Experiment1Config, tmp_path: Path) -> None:
    analysis_mod.enroll_board(captured, "node01")
    df = analysis_mod.reconstruct_board(captured, "node01")
    assert set(df.columns) == {"board", "capture_index", "success", "residual_errors", "confidence", "key_match"}
    assert len(df) == captured.captures_per_board
    # No noise beyond the simulator's default random_flip_prob=0.02 with
    # repetition_factor=5 should reconstruct essentially every capture.
    assert df["key_match"].mean() > 0.8

    csv_path = tmp_path / "results" / "node01" / "reconstruction.csv"
    assert csv_path.exists()


def test_analyze_self_heals_missing_enrollment(captured: Experiment1Config) -> None:
    # No explicit enroll_board/reconstruct_board call first -- analyze()
    # must produce them on demand.
    summary = analysis_mod.analyze(captured)
    assert set(summary["board"]) == {"node01", "node02"}
    for col in ("ber_mean", "ber_std", "mean_inter_hd", "key_match_rate", "stability", "n_captures"):
        assert col in summary.columns


def test_analyze_writes_expected_files(captured: Experiment1Config, tmp_path: Path) -> None:
    analysis_mod.analyze(captured)
    results_dir = tmp_path / "results"
    assert (results_dir / "summary.csv").exists()
    assert (results_dir / "ber_per_capture.csv").exists()
    assert (results_dir / "hd_matrix.csv").exists()


def test_analyze_inter_device_hd_near_half_for_different_devices(captured: Experiment1Config) -> None:
    summary = analysis_mod.analyze(captured)
    # Different simulated "physical" boards should look like independent
    # random bitstrings to each other.
    assert (summary["mean_inter_hd"] > 0.3).all()
    assert (summary["mean_inter_hd"] < 0.7).all()


def test_analyze_single_board_has_zero_inter_hd(tmp_path: Path) -> None:
    cfg = _config(tmp_path, boards=["node01"])
    SRAMCapture(cfg).capture_all()
    summary = analysis_mod.analyze(cfg)
    assert summary.loc[0, "mean_inter_hd"] == 0.0
