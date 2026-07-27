from __future__ import annotations

from pathlib import Path

from energy_simulation.analytics.export import export_simulation
from energy_simulation.analytics.metrics import AnalyticsEngine, compute_node_metrics
from energy_simulation.config.loader import EnergyConfig
from energy_simulation.simulator.engine import SimulationEngine


def test_records_dataframe_schema(fast_config: EnergyConfig):
    result = SimulationEngine(fast_config).run()
    df = AnalyticsEngine(result).records_dataframe()
    for col in ("t_s", "node_id", "state", "soc", "voltage_v", "lyapunov_queue"):
        assert col in df.columns
    assert len(df) == result.timesteps * result.num_nodes


def test_node_metrics_ranges(fast_config: EnergyConfig):
    result = SimulationEngine(fast_config).run()
    metrics = compute_node_metrics(result.node_results[0])
    assert 0.0 <= metrics.mean_soc <= 1.0
    assert metrics.harvested_energy_j >= 0.0
    assert metrics.consumed_energy_j >= 0.0


def test_fleet_metrics_keys(fast_config: EnergyConfig):
    result = SimulationEngine(fast_config).run()
    fleet = AnalyticsEngine(result).fleet_metrics()
    for key in ("num_nodes", "total_harvested_j", "fleet_packet_delivery_rate", "mean_node_lifetime_s"):
        assert key in fleet
    assert fleet["num_nodes"] == float(result.num_nodes)


def test_delivery_rate_at_most_one(fast_config: EnergyConfig):
    result = SimulationEngine(fast_config).run()
    for m in AnalyticsEngine(result).node_metrics():
        if m.packets_created:
            assert 0.0 <= m.packet_delivery_rate <= 1.0


def test_export_writes_all_formats(fast_config: EnergyConfig, tmp_path: Path):
    result = SimulationEngine(fast_config).run()
    written = export_simulation(result, tmp_path)
    assert (tmp_path / "trace.csv").exists()
    assert (tmp_path / "trace.sqlite").exists()
    assert (tmp_path / "node_metrics.json").exists()
    assert (tmp_path / "fleet_metrics.json").exists()
    assert len(written) == 5


def test_empty_analytics_is_safe():
    from energy_simulation.simulator.engine import SimulationResult

    engine = AnalyticsEngine(SimulationResult(config=None))  # type: ignore[arg-type]
    assert engine.records_dataframe().empty
    assert engine.fleet_metrics() == {}
