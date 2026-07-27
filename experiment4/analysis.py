"""Turns ``experiment4_results.csv`` into ``experiment4_summary.csv``:
per-mode success rate, packet delivery ratio, latency/energy/telemetry
averages, false-acceptance/rejection rates, and mode distribution.

Mirrors ``experiment5.statistics``/``experiment2.analyzer``'s
pandas-groupby convention.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from experiment4.models import ModeSummary

_DROPPED_REASON = "dropped_on_link"


def load_results(csv_path: str | Path) -> pd.DataFrame:
    df = pd.read_csv(csv_path)
    df["Reason"] = df["Reason"].fillna("")
    return df


def _is_tampered(reason: pd.Series) -> pd.Series:
    return reason.str.contains("FALSE_ACCEPT", regex=False) | reason.str.contains("forged (correctly rejected)", regex=False)


def summarize(df: pd.DataFrame) -> list[ModeSummary]:
    total_packets = len(df)
    summaries: list[ModeSummary] = []

    for mode, group in df.groupby("Mode", sort=False):
        delivered = group[group["Reason"] != _DROPPED_REASON]
        packet_count = len(group)
        delivered_count = len(delivered)
        success_count = int((delivered["Success"] == 1).sum())

        tampered_mask = _is_tampered(delivered["Reason"])
        tampered = delivered[tampered_mask]
        legitimate = delivered[~tampered_mask]

        false_accepts = int((tampered["Reason"].str.contains("FALSE_ACCEPT", regex=False)).sum())
        false_accept_rate = false_accepts / len(tampered) if len(tampered) else 0.0

        false_rejections = int((legitimate["Success"] == 0).sum())
        false_rejection_rate = false_rejections / len(legitimate) if len(legitimate) else 0.0

        summaries.append(
            ModeSummary(
                mode=str(mode),
                packet_count=packet_count,
                success_count=success_count,
                success_rate=success_count / delivered_count if delivered_count else 0.0,
                packet_delivery_ratio=delivered_count / packet_count if packet_count else 0.0,
                avg_latency_ms=float(delivered["Latency_ms"].mean()) if delivered_count else 0.0,
                avg_energy_uj=float(delivered["Energy_uJ"].mean()) if delivered_count else 0.0,
                avg_voltage_v=float(delivered["Voltage"].mean()) if delivered_count else 0.0,
                avg_current_a=float(delivered["Current"].mean()) if delivered_count else 0.0,
                avg_power_w=float(delivered["Power"].mean()) if delivered_count else 0.0,
                false_acceptance_rate=false_accept_rate,
                false_rejection_rate=false_rejection_rate,
                mode_share=packet_count / total_packets if total_packets else 0.0,
            )
        )
    return summaries


_SUMMARY_FIELDS = (
    "mode",
    "packet_count",
    "success_count",
    "success_rate",
    "packet_delivery_ratio",
    "avg_latency_ms",
    "avg_energy_uj",
    "avg_voltage_v",
    "avg_current_a",
    "avg_power_w",
    "false_acceptance_rate",
    "false_rejection_rate",
    "mode_share",
)


def write_summary(summaries: list[ModeSummary], out_path: str | Path) -> Path:
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    rows = [{field: getattr(s, field) for field in _SUMMARY_FIELDS} for s in summaries]
    pd.DataFrame(rows, columns=_SUMMARY_FIELDS).to_csv(out_path, index=False)
    return out_path


def analyze(results_csv: str | Path, summary_csv: str | Path) -> list[ModeSummary]:
    df = load_results(results_csv)
    summaries = summarize(df)
    write_summary(summaries, summary_csv)
    return summaries
