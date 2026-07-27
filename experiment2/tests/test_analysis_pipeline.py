from __future__ import annotations

from pathlib import Path

from experiment2.analysis.pipeline import run_full_analysis
from experiment2.config import load_experiment2_config


def test_run_full_analysis_writes_every_deliverable(tmp_path: Path):
    cfg = load_experiment2_config()
    artifacts = run_full_analysis(
        cfg,
        results_dir=Path("experiment2/results"),
        output_dir=tmp_path,
    )

    assert artifacts.primitive_statistics_csv.exists()
    assert artifacts.table_primitive_statistics_csv.exists()
    assert artifacts.table_benchmark_configuration_md.exists()
    assert artifacts.statistical_tests_md.exists()

    # 12 figures x 2 formats (png, pdf) = 24 files.
    assert len(artifacts.plot_paths) == 24
    for path in artifacts.plot_paths:
        assert path.exists()
        assert path.stat().st_size > 0

    expected_stems = {
        "execution_time_bar", "energy_bar", "current_boxplot", "power_boxplot", "latency_boxplot",
        "energy_boxplot", "voltage_over_samples", "current_over_samples", "power_over_samples",
        "latency_vs_energy", "sample_count", "energy_contribution_pie",
    }
    written_stems = {p.stem for p in artifacts.plot_paths}
    assert expected_stems == written_stems

    assert {s.primitive for s in artifacts.statistics} == {"idle", "puf", "ascon", "ecdh"}
    assert {r.field for r in artifacts.test_results} == {"latency", "voltage", "current", "power", "energy"}


def test_run_full_analysis_raises_on_empty_results_dir(tmp_path: Path):
    cfg = load_experiment2_config()
    empty_dir = tmp_path / "empty_results"
    empty_dir.mkdir()
    try:
        run_full_analysis(cfg, results_dir=empty_dir, output_dir=tmp_path / "out")
        assert False, "expected FileNotFoundError"
    except FileNotFoundError:
        pass
