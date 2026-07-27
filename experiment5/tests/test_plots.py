from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from experiment5 import analyzer as analyzer_mod
from experiment5.capture import VoltageCapture
from experiment5.config import Experiment5Config, OutputConfig, PlotsConfig, PUFConfig, SimulationConfig
from experiment5.models import ThresholdSet
from experiment5.plots import (
    plot_ber_vs_voltage,
    plot_boxplot,
    plot_combined,
    plot_confidence_vs_voltage,
    plot_thresholds,
    plot_voltage_histogram,
    save_all_plots,
)

_SUMMARY = pd.DataFrame(
    [
        {
            "nominal_voltage_v": 5.0,
            "ber_mean": 0.04,
            "ber_std": 0.002,
            "rf_confidence_mean": 0.99,
            "rf_confidence_std": 0.01,
        },
        {
            "nominal_voltage_v": 4.5,
            "ber_mean": 0.05,
            "ber_std": 0.003,
            "rf_confidence_mean": 0.9,
            "rf_confidence_std": 0.02,
        },
        {
            "nominal_voltage_v": 4.0,
            "ber_mean": 0.07,
            "ber_std": 0.004,
            "rf_confidence_mean": 0.8,
            "rf_confidence_std": 0.03,
        },
    ]
)

_MEASUREMENTS = pd.DataFrame(
    {
        "voltage_label": ["V5.00"] * 3 + ["V4.00"] * 3,
        "voltage_v": [5.01, 4.99, 5.02, 4.0, 3.98, 4.01],
        "ber": [0.04, 0.041, 0.039, 0.07, 0.069, 0.071],
    }
)

_THRESHOLDS = ThresholdSet(
    method="percentile",
    rf_threshold_full=0.95,
    rf_threshold_normal=0.85,
    ber_threshold_full=0.03,
    ber_threshold_normal=0.06,
    correction_margin=0.3,
)


def _plots_config() -> PlotsConfig:
    return PlotsConfig(dpi=72, formats=["png"], figure_width_in=3.0, figure_height_in=2.0)


def test_plot_ber_vs_voltage_writes_file(tmp_path: Path) -> None:
    written = plot_ber_vs_voltage(_SUMMARY, tmp_path / "ber_vs_voltage", _plots_config())
    assert written[0].exists()


def test_plot_confidence_vs_voltage_writes_file(tmp_path: Path) -> None:
    written = plot_confidence_vs_voltage(_SUMMARY, tmp_path / "confidence_vs_voltage", _plots_config())
    assert written[0].exists()


def test_plot_combined_writes_file(tmp_path: Path) -> None:
    written = plot_combined(_SUMMARY, tmp_path / "combined_plot", _plots_config())
    assert written[0].exists()


def test_plot_voltage_histogram_writes_file(tmp_path: Path) -> None:
    written = plot_voltage_histogram(_MEASUREMENTS, tmp_path / "voltage_histogram", _plots_config())
    assert written[0].exists()


def test_plot_thresholds_writes_file(tmp_path: Path) -> None:
    written = plot_thresholds(_SUMMARY, _THRESHOLDS, tmp_path / "thresholds", _plots_config())
    assert written[0].exists()


def test_plot_boxplot_writes_file(tmp_path: Path) -> None:
    written = plot_boxplot(_MEASUREMENTS, tmp_path / "boxplot", _plots_config())
    assert written[0].exists()


@pytest.fixture
def analyzed(tmp_path: Path) -> Experiment5Config:
    cfg = Experiment5Config(
        voltages=[5.0, 4.5, 4.0],
        captures_per_voltage=4,
        simulation=SimulationConfig(enabled=True, seed=11),
        puf=PUFConfig(board="plots-test", bit_length=2048),
        output=OutputConfig(
            output_dir=str(tmp_path / "results"),
            raw_dir=str(tmp_path / "raw"),
            plots_dir=str(tmp_path / "results" / "plots"),
        ),
        plots=_plots_config(),
    )
    VoltageCapture(cfg).capture_all()
    return cfg


def test_save_all_plots_writes_every_required_figure(analyzed: Experiment5Config) -> None:
    measurements_df, summary_df, thresholds = analyzer_mod.run_analysis(analyzed)
    written = save_all_plots(analyzed, measurements_df, summary_df, thresholds)
    names = {p.stem for p in written}
    assert {
        "ber_vs_voltage",
        "confidence_vs_voltage",
        "combined_plot",
        "voltage_histogram",
        "thresholds",
        "boxplot",
    } <= names
