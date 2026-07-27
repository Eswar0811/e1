"""Tests for fog.visualization.plots — chart helpers built on StatisticsEngine."""

from __future__ import annotations

from pathlib import Path

import matplotlib.figure

from fog.analytics.statistics import StatisticsEngine
from fog.database.repository import PacketRecord, PacketRepository
from fog.protocol.enums import AuthResult
from fog.tests.conftest import make_signed_packet
from fog.visualization import plots

_PLOT_FUNCS = (
    plots.plot_auth_result_breakdown,
    plots.plot_packet_rate,
    plots.plot_rssi_snr_scatter,
    plots.plot_node_activity,
    plots.plot_latency_distribution,
    plots.plot_energy_timeline,
)


def _insert(repo: PacketRepository, auth_result: AuthResult, node_id: int = 1) -> None:
    packet = make_signed_packet(node_id=node_id)
    packet.metadata.energy = 75.0
    packet.metadata.latency_ms = 1.5
    record = PacketRecord.from_packet(packet, auth_result)
    repo.insert(record)


def test_every_plot_handles_empty_database(database_config):
    repo = PacketRepository(database_config)
    repo.connect()
    stats = StatisticsEngine(repo)
    for plot_func in _PLOT_FUNCS:
        fig = plot_func(stats)
        assert isinstance(fig, matplotlib.figure.Figure)
    repo.close()


def test_every_plot_renders_with_data(database_config):
    repo = PacketRepository(database_config)
    repo.connect()
    _insert(repo, AuthResult.AUTH_SUCCESS, node_id=1)
    _insert(repo, AuthResult.AUTH_SUCCESS, node_id=2)
    _insert(repo, AuthResult.AUTH_FAIL, node_id=2)

    stats = StatisticsEngine(repo)
    for plot_func in _PLOT_FUNCS:
        fig = plot_func(stats)
        assert isinstance(fig, matplotlib.figure.Figure)
        assert len(fig.axes) >= 1
    repo.close()


def test_plot_packet_rate_handles_zero_width_time_range(database_config):
    """Regression test: every packet landing in the same resample bucket used
    to send matplotlib's datetime tick locator down a near-hanging slow path.
    """
    repo = PacketRepository(database_config)
    repo.connect()
    _insert(repo, AuthResult.AUTH_SUCCESS, node_id=1)
    _insert(repo, AuthResult.AUTH_SUCCESS, node_id=1)
    stats = StatisticsEngine(repo)
    fig = plots.plot_packet_rate(stats)
    assert isinstance(fig, matplotlib.figure.Figure)
    repo.close()


def test_save_all_writes_every_png(database_config, tmp_path: Path):
    repo = PacketRepository(database_config)
    repo.connect()
    _insert(repo, AuthResult.AUTH_SUCCESS, node_id=1)
    stats = StatisticsEngine(repo)

    out_dir = tmp_path / "plots"
    paths = plots.save_all(stats, out_dir)
    assert len(paths) == 6
    for path in paths:
        assert path.exists()
        assert path.stat().st_size > 0
    repo.close()
