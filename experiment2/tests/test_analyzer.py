from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from experiment2.analyzer import PrimitiveAnalyzer, describe, summarize_results_dir, write_summary_csv
from experiment2.config import Experiment2Config, OutputConfig


def _config_with_results_dir(results_dir: Path) -> Experiment2Config:
    return Experiment2Config(output=OutputConfig(results_dir=str(results_dir), plots_dir=str(results_dir / "plots")))


def _write_csv(path: Path, energies: list[float], durations: list[float], powers: list[float]) -> None:
    df = pd.DataFrame(
        {
            "timestamp": range(len(energies)),
            "primitive": ["x"] * len(energies),
            "iteration": range(len(energies)),
            "voltage": [3.3] * len(energies),
            "current": [0.01] * len(energies),
            "power": powers,
            "energy": energies,
            "duration": durations,
        }
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(path, index=False)


def test_describe_known_values() -> None:
    series = pd.Series([1.0, 2.0, 3.0, 4.0, 5.0])
    stats = describe(series, confidence=0.95)
    assert stats.n == 5
    assert stats.mean == pytest.approx(3.0)
    assert stats.median == pytest.approx(3.0)
    assert stats.minimum == pytest.approx(1.0)
    assert stats.maximum == pytest.approx(5.0)
    assert stats.std == pytest.approx(series.std(ddof=1))
    assert stats.ci_low < stats.mean < stats.ci_high


def test_describe_empty_series_is_nan() -> None:
    stats = describe(pd.Series([], dtype=float))
    assert stats.n == 0
    assert stats.mean != stats.mean  # NaN != NaN


def test_describe_single_value_has_zero_std_and_no_margin() -> None:
    stats = describe(pd.Series([7.0]))
    assert stats.n == 1
    assert stats.std == 0.0
    assert stats.ci_low == stats.ci_high == 7.0


def test_primitive_analyzer_missing_file_returns_empty_dataframe(tmp_path: Path) -> None:
    analyzer = PrimitiveAnalyzer(tmp_path / "missing.csv")
    assert analyzer.dataframe().empty
    summary = analyzer.summarize("puf")
    assert summary.n == 0
    assert summary.primitive == "puf"


def test_primitive_analyzer_summarizes_real_csv(tmp_path: Path) -> None:
    csv_path = tmp_path / "puf.csv"
    _write_csv(csv_path, energies=[1e-6, 2e-6, 3e-6], durations=[0.001, 0.002, 0.003], powers=[0.01, 0.02, 0.03])
    summary = PrimitiveAnalyzer(csv_path).summarize("puf")
    assert summary.n == 3
    assert summary.energy_j.mean == pytest.approx(2e-6)
    assert summary.duration_s.mean == pytest.approx(0.002)


def test_summarize_results_dir_builds_one_row_per_primitive(tmp_path: Path) -> None:
    _write_csv(tmp_path / "puf.csv", [1e-6, 2e-6], [0.001, 0.002], [0.01, 0.02])
    _write_csv(tmp_path / "ascon.csv", [3e-6, 4e-6], [0.003, 0.004], [0.03, 0.04])
    cfg = _config_with_results_dir(tmp_path)
    df = summarize_results_dir(cfg, primitives=["puf", "ascon", "ecdh"])
    assert list(df["primitive"]) == ["puf", "ascon", "ecdh"]
    assert df.loc[df["primitive"] == "ecdh", "n"].iloc[0] == 0
    assert df.loc[df["primitive"] == "puf", "energy_j_mean"].iloc[0] == pytest.approx(1.5e-6)


def test_write_summary_csv_persists_to_disk(tmp_path: Path) -> None:
    _write_csv(tmp_path / "puf.csv", [1e-6, 2e-6], [0.001, 0.002], [0.01, 0.02])
    cfg = _config_with_results_dir(tmp_path)
    out_path = write_summary_csv(cfg, primitives=["puf"])
    assert out_path.exists()
    reloaded = pd.read_csv(out_path)
    assert reloaded.loc[0, "primitive"] == "puf"
