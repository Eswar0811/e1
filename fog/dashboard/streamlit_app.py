"""Live Streamlit dashboard over the fog packet database.

Run with:  streamlit run fog/dashboard/streamlit_app.py
(or ``fog dashboard`` via the Typer CLI in fog/app/cli.py)

Reads whichever config.yaml/database.yaml are active — it doesn't care
whether the packets underneath came from the simulator or real hardware.
"""

from __future__ import annotations

import json
import time
from pathlib import Path

import pandas as pd
import streamlit as st

from fog.analytics.statistics import StatisticsEngine
from fog.config.loader import FogConfig, load_full_config
from fog.database.export import export_csv, export_json
from fog.database.repository import PacketRepository
from fog.database.testbed_repository import TestbedRepository
from fog.testbed.analytics import TestbedAnalytics
from fog.testbed.reports import ReportGenerator
from fog.visualization import plots

_SUCCESS = "AUTH_SUCCESS"


def _inject_dark_mode_css() -> None:
    st.markdown(
        """
        <style>
        .stApp { background-color: #0e1117; color: #e6e6e6; }
        </style>
        """,
        unsafe_allow_html=True,
    )


def _render_live_pipeline_tab(config: FogConfig) -> None:
    st.caption(f"app: {config.app.app_name} | source: {config.app.source.type.value} | db: {config.database.path}")

    repo = PacketRepository(config.database)
    repo.connect()
    stats = StatisticsEngine(repo)

    with st.sidebar:
        st.header("Controls")
        limit = st.slider("Rows to analyze", 100, 20000, 2000, step=100)
        auto_refresh = st.checkbox("Auto-refresh", value=True)
        refresh_s = st.number_input(
            "Refresh interval (s)", min_value=0.5, value=float(config.app.dashboard.refresh_interval_s)
        )
        if st.button("Export CSV"):
            path = export_csv(repo)
            st.success(f"Exported to {path}")
        if st.button("Export JSON"):
            path = export_json(repo)
            st.success(f"Exported to {path}")

    summary = stats.summary(limit)
    total = summary.get("total_packets", 0)

    if total == 0:
        st.info("No packets in the database yet — run the pipeline (e.g. `fog run`) to populate it.")
        repo.close()
        return

    col1, col2, col3, col4, col5 = st.columns(5)
    col1.metric("Packets", total)
    col2.metric("Nodes", summary.get("unique_nodes", 0))
    col3.metric("Success Rate", f"{summary.get('success_rate', 0) * 100:.1f}%")
    col4.metric("Avg Latency", f"{summary.get('avg_latency_ms', 0):.2f} ms")
    avg_energy = summary.get("avg_energy")
    col5.metric("Avg Energy", f"{avg_energy:.1f}%" if avg_energy is not None else "n/a")

    detection = stats.detection_metrics(limit)
    st.subheader("Attack Detection Accuracy (vs. simulator ground truth)")
    d1, d2, d3, d4 = st.columns(4)
    d1.metric("Precision", f"{detection.precision * 100:.1f}%")
    d2.metric("Recall", f"{detection.recall * 100:.1f}%")
    d3.metric("F1", f"{detection.f1:.3f}")
    d4.metric("Accuracy", f"{detection.accuracy * 100:.1f}%")

    st.subheader("Live Charts")
    row1_left, row1_right = st.columns(2)
    row1_left.pyplot(plots.plot_auth_result_breakdown(stats, limit))
    row1_right.pyplot(plots.plot_packet_rate(stats, limit))

    row2_left, row2_right = st.columns(2)
    row2_left.pyplot(plots.plot_rssi_snr_scatter(stats, limit))
    row2_right.pyplot(plots.plot_node_activity(stats, limit))

    row3_left, row3_right = st.columns(2)
    row3_left.pyplot(plots.plot_latency_distribution(stats, limit))
    row3_right.pyplot(plots.plot_energy_timeline(stats, limit))

    st.subheader("Per-Node Statistics")
    st.dataframe(stats.per_node(limit), use_container_width=True)

    st.subheader("Recent Packets")
    recent = pd.DataFrame(repo.fetch_recent(50))
    st.dataframe(recent, use_container_width=True)

    repo.close()

    if auto_refresh:
        time.sleep(refresh_s)
        st.rerun()


def _render_testbed_tab(config: FogConfig) -> None:
    """The Observer-pattern payoff: reads whatever :class:`~fog.testbed.observer.
    JsonSnapshotObserver` last wrote for an in-progress run, plus every finished
    run's persisted events — the dashboard never talks to a running engine directly.
    """
    repo = TestbedRepository(config.testbed)
    repo.connect()
    runs = repo.fetch_runs(50)

    if not runs:
        st.info("No testbed runs yet — try `fog testbed run normal_operation` from the CLI.")
        repo.close()
        return

    run_ids = [row["run_id"] for row in runs]
    selected = st.selectbox("Run", run_ids)
    run_row = repo.fetch_run(selected)
    events = repo.fetch_events(selected)
    repo.close()

    live_path = Path(config.testbed.output_dir) / selected / "live_status.json"
    if live_path.exists():
        try:
            live = json.loads(live_path.read_text(encoding="utf-8"))
            age_s = time.time() - live.get("updated_at", time.time())
            st.caption(
                f"live status: **{live.get('status')}** at simulated t={live.get('simulated_time_s', 0):.1f}s "
                f"(snapshot updated {age_s:.1f}s ago) — sent={live.get('sent')} delivered={live.get('delivered')} "
                f"auth_fail={live.get('auth_fail')}"
            )
        except (json.JSONDecodeError, OSError):
            pass

    analytics = TestbedAnalytics(events)
    if analytics.is_empty:
        st.info("No events recorded for this run yet — it may still be starting.")
        return

    st.caption(
        f"scenario={run_row['scenario']}  nodes={run_row['node_count']}  "
        f"duration_s={run_row['duration_s']}  seed={run_row['seed']}"
    )

    summary = analytics.summary_table()
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Packet Delivery Ratio", f"{summary['packet_delivery_ratio'] * 100:.1f}%")
    c2.metric("Auth Success Rate", f"{summary['auth_success_rate'] * 100:.1f}%")
    c3.metric("Replay Detection Rate", f"{summary['replay_detection_rate'] * 100:.1f}%")
    c4.metric("Detection F1", f"{summary['detection_f1']:.3f}")

    st.subheader("Charts")
    figures = ReportGenerator().build_figures(analytics)
    figure_items = list(figures.items())
    for i in range(0, len(figure_items), 2):
        cols = st.columns(2)
        for col, (_, fig) in zip(cols, figure_items[i : i + 2]):
            col.pyplot(fig)

    st.subheader("Per-Node Activity")
    st.dataframe(analytics.node_activity(), use_container_width=True)

    st.subheader("Recent Events")
    st.dataframe(analytics.dataframe.tail(50), use_container_width=True)


def main() -> None:
    st.set_page_config(page_title="EH-CLAP Fog Dashboard", layout="wide")
    config = load_full_config()

    if config.app.dashboard.dark_mode:
        _inject_dark_mode_css()

    st.title("EH-CLAP v3 — Fog Node Dashboard")
    live_tab, testbed_tab = st.tabs(["Live Pipeline", "Testbed Runs"])
    with live_tab:
        _render_live_pipeline_tab(config)
    with testbed_tab:
        _render_testbed_tab(config)


if __name__ == "__main__":
    main()
