from __future__ import annotations

from pathlib import Path

import pytest

from experiment5 import analyzer as analyzer_mod
from experiment5.capture import VoltageCapture
from experiment5.config import Experiment5Config, OutputConfig, PUFConfig, SimulationConfig


def _output_config(tmp_path: Path) -> OutputConfig:
    return OutputConfig(
        output_dir=str(tmp_path / "results"),
        raw_dir=str(tmp_path / "raw"),
        plots_dir=str(tmp_path / "results" / "plots"),
    )


def _config(tmp_path: Path, voltages=None, captures_per_voltage: int = 4) -> Experiment5Config:
    return Experiment5Config(
        voltages=voltages if voltages is not None else [5.0, 4.5, 4.0],
        captures_per_voltage=captures_per_voltage,
        simulation=SimulationConfig(enabled=True, seed=7),
        puf=PUFConfig(board="test-anchor", bit_length=2048),
        output=_output_config(tmp_path),
    )


def test_puf_analyzer_simulated_reference_measures_ber(tmp_path: Path) -> None:
    cfg = _config(tmp_path)
    analyzer = analyzer_mod.PUFAnalyzer(cfg)
    measurement = analyzer.measure(5.0, 0)
    assert 0.0 <= measurement.ber <= 0.5
    assert isinstance(measurement.key_match, bool)


def test_puf_analyzer_ber_increases_as_voltage_drops(tmp_path: Path) -> None:
    cfg = _config(tmp_path)
    analyzer = analyzer_mod.PUFAnalyzer(cfg)
    n = 10
    high_ber = [analyzer.measure(5.0, i).ber for i in range(n)]
    low_ber = [analyzer.measure(4.0, i).ber for i in range(n)]
    assert sum(low_ber) / n > sum(high_ber) / n


def test_puf_analyzer_missing_experiment1_reference_raises(tmp_path: Path) -> None:
    cfg = _config(tmp_path)
    cfg = cfg.model_copy(update={"puf": PUFConfig(board="never-enrolled", reference_source="experiment1")})
    with pytest.raises(analyzer_mod.PUFAnalyzerError, match="no enrolled reference"):
        analyzer_mod.PUFAnalyzer(cfg)


def test_puf_analyzer_loads_real_experiment1_reference(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """reference_source='experiment1' loads a real ehclap-puf enrollment
    (via experiment1.analysis.enroll_board) instead of enrolling a fresh
    simulated one -- this is the real-hardware-mode integration point."""
    import experiment1.config as e1_config_mod
    from experiment1 import analysis as e1_analysis
    from experiment1.capture import SimulatedSRAMSource
    from experiment1.config import Experiment1Config
    from experiment1.config import SimulationConfig as E1SimulationConfig

    board = "exp5-real-anchor"
    e1_cfg = Experiment1Config(
        bit_length=2048,
        simulation=E1SimulationConfig(enabled=True, seed=21),
        output=e1_config_mod.OutputConfig(
            output_dir=str(tmp_path / "e1_results"),
            raw_dir=str(tmp_path / "e1_raw"),
            plots_dir=str(tmp_path / "e1_plots"),
        ),
    )
    with SimulatedSRAMSource(e1_cfg, board) as source:
        captures = [source.read_capture(i) for i in range(20)]
    e1_analysis.enroll_board(e1_cfg, board, captures=captures)

    monkeypatch.setattr(e1_config_mod, "load_experiment1_config", lambda *a, **kw: e1_cfg)

    cfg = _config(tmp_path)
    cfg = cfg.model_copy(update={"puf": PUFConfig(board=board, reference_source="experiment1")})
    analyzer = analyzer_mod.PUFAnalyzer(cfg)
    assert analyzer._generator is None

    # measure() requires a voltage-parameterized generator (simulation-mode
    # only) and must refuse to guess in real-hardware mode.
    with pytest.raises(analyzer_mod.PUFAnalyzerError, match="measure_capture"):
        analyzer.measure(5.0, 0)

    # measure_capture() is the real-hardware path: BER/key-match against an
    # already-captured RawCapture.
    with SimulatedSRAMSource(e1_cfg, board) as source:
        fresh_capture = source.read_capture(999)
    measurement = analyzer.measure_capture(fresh_capture)
    assert 0.0 <= measurement.ber <= 0.5
    assert isinstance(measurement.key_match, bool)


def test_rf_analyzer_missing_torch_raises(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(analyzer_mod, "_torch", None)
    cfg = _config(tmp_path)
    with pytest.raises(analyzer_mod.RFAnalyzerError, match="requires experiment3"):
        analyzer_mod.RFAnalyzer(cfg)


def test_rf_analyzer_measures_confidence(tmp_path: Path) -> None:
    cfg = _config(tmp_path)
    analyzer = analyzer_mod.RFAnalyzer(cfg)
    measurement = analyzer.measure(5.0, 0)
    assert 0.0 <= measurement.confidence <= 1.0
    assert measurement.predicted_node in ("node1", "node2", "node3")
    assert abs(sum(measurement.class_probabilities.values()) - 1.0) < 1e-3


def test_rf_analyzer_confidence_decreases_as_voltage_drops(tmp_path: Path) -> None:
    cfg = _config(tmp_path)
    analyzer = analyzer_mod.RFAnalyzer(cfg)
    n = 5
    high_conf = [analyzer.measure(5.0, i).confidence for i in range(n)]
    low_conf = [analyzer.measure(4.0, i).confidence for i in range(n)]
    assert sum(low_conf) / n < sum(high_conf) / n


def test_rf_analyzer_no_degradation_outside_simulation(tmp_path: Path) -> None:
    cfg = _config(tmp_path)
    cfg = cfg.model_copy(update={"simulation": SimulationConfig(enabled=False, seed=7)})
    analyzer = analyzer_mod.RFAnalyzer(cfg)
    high = analyzer.measure(5.0, 0).confidence
    low = analyzer.measure(4.0, 0).confidence
    assert high == pytest.approx(low)


def test_rf_analyzer_missing_spectrograms_raises(tmp_path: Path) -> None:
    from experiment5.config import RFConfig

    empty_dir = tmp_path / "empty_spectrograms"
    empty_dir.mkdir()
    cfg = _config(tmp_path)
    cfg = cfg.model_copy(update={"rf": RFConfig(spectrogram_dir=str(empty_dir))})
    with pytest.raises(analyzer_mod.RFAnalyzerError, match="no spectrogram PNGs"):
        analyzer_mod.RFAnalyzer(cfg)


def test_run_analysis_end_to_end(tmp_path: Path) -> None:
    cfg = _config(tmp_path, voltages=[5.0, 4.5, 4.0], captures_per_voltage=4)
    VoltageCapture(cfg).capture_all()
    measurements_df, summary_df, thresholds = analyzer_mod.run_analysis(cfg)

    assert len(summary_df) == 3
    assert len(measurements_df) == 12
    assert set(summary_df["auth_mode"]) <= {"FULL", "NORMAL", "LIGHT"}
    assert thresholds.tau_bins
    assert (tmp_path / "results" / "measurements.csv").exists()
    assert (tmp_path / "results" / "summary.csv").exists()
    assert (tmp_path / "results" / "thresholds.json").exists()


def test_run_analysis_requires_prior_capture(tmp_path: Path) -> None:
    cfg = _config(tmp_path)
    with pytest.raises(FileNotFoundError):
        analyzer_mod.run_analysis(cfg)


def test_run_analysis_rejects_mixed_sources(tmp_path: Path) -> None:
    cfg = _config(tmp_path, voltages=[5.0, 4.5])
    VoltageCapture(cfg).capture_all()

    # Hand-corrupt one raw CSV to claim a "serial" (real) source, simulating
    # a mixed simulated/real report.
    raw_path = tmp_path / "raw" / "V4.50.csv"
    content = raw_path.read_text(encoding="utf-8").replace("simulated", "serial")
    raw_path.write_text(content, encoding="utf-8")

    with pytest.raises(ValueError, match="mix data sources"):
        analyzer_mod.run_analysis(cfg)
