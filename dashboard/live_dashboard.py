"""Phase H9 -- live dashboard over the Phase H authentication decision log.

Run with::

    streamlit run dashboard/live_dashboard.py

A standalone app (not a modification of ``fog/dashboard/streamlit_app.py``):
it reads ``configs/authentication.yaml``'s ``decisions_csv_path`` through
:class:`authentication.statistics.AuthenticationStatistics`, independent of
fog's own sqlite-backed dashboard, since the two pipelines log independently
(see :mod:`authentication.statistics`).
"""

from __future__ import annotations

import time

import matplotlib.pyplot as plt
import pandas as pd
import streamlit as st

from authentication.config import load_authentication_config
from authentication.statistics import AuthenticationStatistics

_ACCEPT_COLOR = "#2ecc71"
_REJECT_COLOR = "#e74c3c"


def _inject_dark_mode_css() -> None:
    st.markdown(
        """
        <style>
        .stApp { background-color: #0e1117; color: #e6e6e6; }
        </style>
        """,
        unsafe_allow_html=True,
    )


def _plot_accept_reject(df: pd.DataFrame) -> plt.Figure:
    counts = df["authentication_result"].value_counts()
    fig, ax = plt.subplots(figsize=(5, 4))
    colors = [_ACCEPT_COLOR if label == "ACCEPT" else _REJECT_COLOR for label in counts.index]
    ax.bar(counts.index, counts.values, color=colors)
    ax.set_title("Authentication Decisions")
    ax.set_ylabel("packets")
    return fig


def _plot_confidence_hist(df: pd.DataFrame) -> plt.Figure:
    fig, ax = plt.subplots(figsize=(5, 4))
    confidence = pd.to_numeric(df["confidence"], errors="coerce").dropna()
    if confidence.empty:
        ax.text(0.5, 0.5, "no RF confidence samples yet", ha="center", va="center")
    else:
        ax.hist(confidence, bins=20, color="#3498db", edgecolor="white")
    ax.set_title("RF Confidence (Cphi) Distribution")
    ax.set_xlabel("confidence")
    ax.set_ylabel("packets")
    return fig


def _plot_latency_breakdown(df: pd.DataFrame) -> plt.Figure:
    fig, ax = plt.subplots(figsize=(5, 4))
    stages = ["capture_latency_ms", "preprocessing_latency_ms", "inference_latency_ms", "authentication_latency_ms"]
    means = [pd.to_numeric(df[stage], errors="coerce").mean() for stage in stages]
    labels = ["capture", "preprocessing", "inference", "authentication"]
    ax.bar(labels, means, color="#9b59b6")
    ax.set_title("Average Latency by Stage")
    ax.set_ylabel("ms")
    ax.tick_params(axis="x", rotation=20)
    return fig


def _plot_energy_timeline(df: pd.DataFrame) -> plt.Figure:
    fig, ax = plt.subplots(figsize=(5, 4))
    voltage = pd.to_numeric(df["voltage_v"], errors="coerce")
    ax.plot(range(len(voltage)), voltage, color="#f1c40f")
    ax.set_title("Voltage Over Time")
    ax.set_xlabel("packet #")
    ax.set_ylabel("volts")
    return fig


def render(csv_path: str) -> None:
    stats = AuthenticationStatistics(csv_path)
    df = stats.dataframe()

    with st.sidebar:
        st.header("Controls")
        auto_refresh = st.checkbox("Auto-refresh", value=True)
        refresh_s = st.number_input("Refresh interval (s)", min_value=0.5, value=2.0)
        st.caption(f"decision log: {csv_path}")

    if df.empty:
        st.info("No decisions logged yet -- run `receiver.live_receiver.LiveReceiver` to populate the decision log.")
        if auto_refresh:
            time.sleep(refresh_s)
            st.rerun()
        return

    summary = stats.summary()
    col1, col2, col3, col4, col5 = st.columns(5)
    col1.metric("Packets", summary["total_packets"])
    col2.metric("Accepted", summary["accepted"])
    col3.metric("Rejected", summary["rejected"])
    col4.metric("Accept Rate", f"{(summary['accept_rate'] or 0) * 100:.1f}%")
    col5.metric("Avg Latency", f"{summary['avg_latency_ms']:.2f} ms")

    avg_confidence = summary.get("avg_confidence")
    if avg_confidence is not None:
        st.caption(f"Average RF confidence: {avg_confidence:.4f}")
    else:
        st.caption("Average RF confidence: n/a")

    rates = stats.detection_rates()
    if rates.has_ground_truth:
        st.subheader("Attack Detection (vs. simulator ground truth)")
        d1, d2 = st.columns(2)
        far = rates.false_accept_rate
        frr = rates.false_reject_rate
        d1.metric("False Accept Rate", f"{far * 100:.2f}%" if far is not None else "n/a")
        d2.metric("False Reject Rate", f"{frr * 100:.2f}%" if frr is not None else "n/a")

    st.subheader("Live Charts")
    row1_left, row1_right = st.columns(2)
    row1_left.pyplot(_plot_accept_reject(df))
    row1_right.pyplot(_plot_confidence_hist(df))

    row2_left, row2_right = st.columns(2)
    row2_left.pyplot(_plot_latency_breakdown(df))
    row2_right.pyplot(_plot_energy_timeline(df))

    st.subheader("Per-Device Statistics")
    st.dataframe(stats.per_node(), use_container_width=True)

    st.subheader("Decision History")
    st.dataframe(df.tail(50).iloc[::-1], use_container_width=True)

    if auto_refresh:
        time.sleep(refresh_s)
        st.rerun()


def main() -> None:
    st.set_page_config(page_title="EH-CLAP RF Authentication Dashboard", layout="wide")
    config = load_authentication_config()
    _inject_dark_mode_css()
    st.title("EH-CLAP — RF-Aware Authentication Dashboard (Phase H)")
    render(config.decisions_csv_path)


if __name__ == "__main__":
    main()
