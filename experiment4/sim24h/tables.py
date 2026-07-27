"""5 publication tables for the 24h simulation, written as CSV -- same
``df.to_csv(out_path, index=False)`` convention as
``experiment4.analysis_full.write_table_*``.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from experiment4.sim24h.attack_stats import _delivered, compute_attack_summary
from experiment4.sim24h.plots import compute_mode_transitions

_MODE_ORDER = ["FULL", "NORMAL", "LIGHT"]


# -------------------------------------------------------------------- #
# Table 1 -- Authentication Summary
# -------------------------------------------------------------------- #
def compute_authentication_summary(df: pd.DataFrame) -> pd.DataFrame:
    packets = len(df)
    accepted = int((df["Success"] == 1).sum())
    rejected = packets - accepted

    delivered = _delivered(df)
    attacks = delivered[delivered["AttackType"] != "Normal"]
    normal = delivered[delivered["AttackType"] == "Normal"]
    far = 100.0 * (attacks["Success"] == 1).sum() / len(attacks) if len(attacks) else float("nan")
    frr = 100.0 * (normal["Success"] == 0).sum() / len(normal) if len(normal) else float("nan")

    return pd.DataFrame(
        [
            {
                "Packets": packets,
                "Accepted": accepted,
                "Rejected": rejected,
                "FAR (%)": far,
                "FRR (%)": frr,
                "Success (%)": 100.0 * accepted / packets if packets else float("nan"),
                "Failure (%)": 100.0 * rejected / packets if packets else float("nan"),
            }
        ]
    )


def write_table_authentication_summary(df: pd.DataFrame, out_path: Path) -> Path:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    compute_authentication_summary(df).to_csv(out_path, index=False)
    return out_path


# -------------------------------------------------------------------- #
# Table 2 -- Energy Summary
# -------------------------------------------------------------------- #
def compute_energy_summary(df: pd.DataFrame, hourly: pd.DataFrame) -> pd.DataFrame:
    total_harvested_j = float(hourly["energy_harvested_uj"].sum()) / 1e6
    total_consumed_j = float(hourly["energy_consumed_uj"].sum()) / 1e6
    final_battery_j = float(df.sort_values("Timestamp").groupby("Node")["BatteryRemaining_J"].last().mean())
    return pd.DataFrame(
        [
            {
                "Harvested (J)": total_harvested_j,
                "Consumed (J)": total_consumed_j,
                "Remaining (J, avg. across nodes at 24h)": final_battery_j,
                "Average packet energy (µJ)": float(df["Energy_uJ"].mean()),
                "Maximum packet energy (µJ)": float(df["Energy_uJ"].max()),
                "Minimum packet energy (µJ)": float(df[df["Energy_uJ"] > 0]["Energy_uJ"].min()),
            }
        ]
    )


def write_table_energy_summary(df: pd.DataFrame, hourly: pd.DataFrame, out_path: Path) -> Path:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    compute_energy_summary(df, hourly).to_csv(out_path, index=False)
    return out_path


# -------------------------------------------------------------------- #
# Table 3 -- Authentication Mode (time-in-mode + transitions)
# -------------------------------------------------------------------- #
def compute_mode_time(df: pd.DataFrame) -> pd.DataFrame:
    total = len(df)
    counts = df["Mode"].value_counts()
    transitions = compute_mode_transitions(df)
    rows = []
    for mode in _MODE_ORDER:
        rows.append(
            {
                "Mode": mode,
                "Packets": int(counts.get(mode, 0)),
                "Time share (%)": 100.0 * counts.get(mode, 0) / total if total else float("nan"),
                "Transitions into this mode": int(sum(v for k, v in transitions.items() if k.endswith(f"→{mode}"))),
            }
        )
    return pd.DataFrame(rows)


def write_table_mode_time(df: pd.DataFrame, out_path: Path) -> Path:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    compute_mode_time(df).to_csv(out_path, index=False)
    return out_path


# -------------------------------------------------------------------- #
# Table 4 -- Attack Summary (direct reuse of attack_stats.compute_attack_summary)
# -------------------------------------------------------------------- #
def write_table_attack_summary(df: pd.DataFrame, out_path: Path) -> Path:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    table = compute_attack_summary(df).rename(
        columns={
            "attack_type": "Attack Type",
            "packet_count": "Packets",
            "detection_rate_pct": "Detection %",
            "false_accept_rate_pct": "False Accept %",
            "false_reject_rate_pct": "False Reject %",
        }
    )
    table.to_csv(out_path, index=False)
    return out_path


# -------------------------------------------------------------------- #
# Table 5 -- Hourly Summary (24 rows)
# -------------------------------------------------------------------- #
def write_table_hourly_summary(hourly: pd.DataFrame, out_path: Path) -> Path:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    table = hourly[
        [
            "hour",
            "packets",
            "energy_consumed_uj",
            "avg_latency_ms",
            "dominant_mode",
            "battery_remaining_pct",
        ]
    ].rename(
        columns={
            "hour": "Hour",
            "packets": "Packets",
            "energy_consumed_uj": "Energy consumed (µJ)",
            "avg_latency_ms": "Avg latency (ms)",
            "dominant_mode": "Mode",
            "battery_remaining_pct": "Battery (%)",
        }
    )
    table.to_csv(out_path, index=False)
    return out_path
