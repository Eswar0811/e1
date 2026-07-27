from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from experiment1 import analysis as analysis_mod
from experiment1.capture import SRAMCapture
from experiment1.config import Experiment1Config, OutputConfig, PlotsConfig, SimulationConfig
from experiment1.plots import (
    plot_ber_histogram,
    plot_boxplot,
    plot_hd_histogram,
    plot_heatmap,
    plot_reference_bits,
    save_all_plots,
)


def _plots_config() -> PlotsConfig:
    return PlotsConfig(dpi=72, formats=["png"], figure_width_in=3.0, figure_height_in=2.0)


def test_plot_ber_histogram_writes_file(tmp_path: Path) -> None:
    df = pd.DataFrame({"board": ["node01"] * 5 + ["node02"] * 5, "ber": np.linspace(0.02, 0.08, 10)})
    written = plot_ber_histogram(df, tmp_path / "ber_histogram", _plots_config())
    assert len(written) == 1
    assert written[0].exists()


def test_plot_boxplot_writes_file(tmp_path: Path) -> None:
    df = pd.DataFrame({"board": ["node01"] * 5 + ["node02"] * 5, "ber": np.linspace(0.02, 0.08, 10)})
    written = plot_boxplot(df, tmp_path / "boxplot", _plots_config())
    assert written[0].exists()


def test_plot_hd_histogram_writes_file(tmp_path: Path) -> None:
    hd = pd.DataFrame(
        [[0.0, 0.5, 0.49], [0.5, 0.0, 0.51], [0.49, 0.51, 0.0]], index=["a", "b", "c"], columns=["a", "b", "c"]
    )
    written = plot_hd_histogram(hd, tmp_path / "hd_histogram", _plots_config())
    assert written[0].exists()


def test_plot_hd_histogram_handles_single_board(tmp_path: Path) -> None:
    hd = pd.DataFrame([[0.0]], index=["a"], columns=["a"])
    written = plot_hd_histogram(hd, tmp_path / "hd_histogram", _plots_config())
    assert written[0].exists()


def test_plot_heatmap_writes_file(tmp_path: Path) -> None:
    hd = pd.DataFrame([[0.0, 0.5], [0.5, 0.0]], index=["a", "b"], columns=["a", "b"])
    written = plot_heatmap(hd, tmp_path / "heatmap", _plots_config())
    assert written[0].exists()


def test_plot_reference_bits_multi_board(tmp_path: Path) -> None:
    refs = {"node01": np.random.default_rng(0).integers(0, 2, size=64).astype(np.uint8)}
    refs["node02"] = np.random.default_rng(1).integers(0, 2, size=64).astype(np.uint8)
    written = plot_reference_bits(refs, tmp_path / "reference_bits", _plots_config())
    assert written[0].exists()


def test_plot_reference_bits_single_board(tmp_path: Path) -> None:
    refs = {"node01": np.zeros(64, dtype=np.uint8)}
    written = plot_reference_bits(refs, tmp_path / "reference_bits", _plots_config())
    assert written[0].exists()


@pytest.fixture
def analyzed(tmp_path: Path) -> Experiment1Config:
    cfg = Experiment1Config(
        boards=["node01", "node02"],
        captures_per_board=10,
        bit_length=2048,
        simulation=SimulationConfig(enabled=True, seed=2),
        output=OutputConfig(
            output_dir=str(tmp_path / "results"),
            raw_dir=str(tmp_path / "raw"),
            plots_dir=str(tmp_path / "results" / "plots"),
        ),
        plots=_plots_config(),
    )
    SRAMCapture(cfg).capture_all()
    analysis_mod.analyze(cfg)
    return cfg


def test_save_all_plots_writes_every_required_figure(analyzed: Experiment1Config) -> None:
    written = save_all_plots(analyzed)
    names = {p.stem for p in written}
    assert {"ber_histogram", "hd_histogram", "boxplot", "heatmap", "reference_bits"} <= names


def test_save_all_plots_handles_missing_results(tmp_path: Path) -> None:
    cfg = Experiment1Config(
        output=OutputConfig(
            output_dir=str(tmp_path / "results"),
            raw_dir=str(tmp_path / "raw"),
            plots_dir=str(tmp_path / "results" / "plots"),
        )
    )
    written = save_all_plots(cfg)
    assert written == []
