from __future__ import annotations

from pathlib import Path

from energy_simulation.analytics.metrics import AnalyticsEngine
from energy_simulation.config.loader import EnergyConfig
from energy_simulation.simulator.engine import SimulationEngine
from energy_simulation.visualization import plots


def _dfs(cfg: EnergyConfig):
    result = SimulationEngine(cfg).run()
    engine = AnalyticsEngine(result)
    return engine.records_dataframe(), engine.node_metrics_dataframe()


def test_single_node_plots_write_all_formats(fast_config: EnergyConfig, tmp_path: Path):
    df, _ = _dfs(fast_config)
    cfg = fast_config.plots.model_copy(update={"formats": ["png", "svg", "pdf"]})
    written = plots.plot_soc_vs_time(df, 0, tmp_path / "soc", cfg)
    assert {p.suffix for p in written} == {".png", ".svg", ".pdf"}
    for p in written:
        assert p.exists() and p.stat().st_size > 0


def test_save_all_node_plots(fast_config: EnergyConfig, tmp_path: Path):
    df, _ = _dfs(fast_config)
    cfg = fast_config.plots.model_copy(update={"formats": ["png"]})
    written = plots.save_all_node_plots(df, 0, tmp_path, cfg)
    assert len(written) == 8
    assert all(p.exists() for p in written)


def test_save_all_fleet_plots(fast_config: EnergyConfig, tmp_path: Path):
    df, nm = _dfs(fast_config)
    cfg = fast_config.plots.model_copy(update={"formats": ["png"]})
    written = plots.save_all_fleet_plots(df, nm, tmp_path, cfg)
    assert len(written) == 4
    assert all(p.exists() for p in written)


def test_auth_success_vs_energy_plot(fast_config: EnergyConfig, tmp_path: Path):
    df, _ = _dfs(fast_config)
    cfg = fast_config.plots.model_copy(update={"formats": ["png"]})
    written = plots.plot_auth_success_vs_energy(df, tmp_path / "auth_energy", cfg)
    assert written[0].exists()


def test_unknown_style_falls_back(fast_config: EnergyConfig, tmp_path: Path):
    df, _ = _dfs(fast_config)
    cfg = fast_config.plots.model_copy(update={"formats": ["png"], "style": "not-a-real-style"})
    written = plots.plot_energy_vs_time(df, 0, tmp_path / "e", cfg)
    assert written[0].exists()
