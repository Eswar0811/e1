"""24-row hourly aggregation of the packet log -- feeds Table 5 (Hourly
Summary) and the hourly-bar/percentage figures. Genuinely new aggregation
logic (plain pandas groupby), not a rewrite of anything in
:mod:`experiment4.analysis_full` -- that module's per-mode aggregates
(:func:`~experiment4.analysis_full.compute_mode_metrics`) answer a different
question (static cross-mode comparison) than "what happened each hour of a
continuous 24h run."
"""

from __future__ import annotations

import pandas as pd

_MODE_ORDER = ["FULL", "NORMAL", "LIGHT"]


def compute_hourly_stats(df: pd.DataFrame) -> pd.DataFrame:
    """One row per hour (0..23) of :data:`experiment4.sim24h.models.SIM24H_CSV_FIELDS`-shaped ``df``."""
    working = df.copy()
    working["HourBucket"] = working["Hour"].astype(int).clip(0, 23)

    rows = []
    for hour in range(24):
        group = working[working["HourBucket"] == hour]
        packets = len(group)
        success = int((group["Success"] == 1).sum())
        failure = packets - success
        mode_counts = group["Mode"].value_counts()
        mode_pct = {mode: (100.0 * mode_counts.get(mode, 0) / packets if packets else 0.0) for mode in _MODE_ORDER}
        attack_counts = group["AttackType"].value_counts()
        rows.append(
            {
                "hour": hour,
                "packets": packets,
                "success": success,
                "failure": failure,
                "success_rate_pct": 100.0 * success / packets if packets else float("nan"),
                "energy_consumed_uj": float(group["Energy_uJ"].sum()),
                "energy_harvested_uj": float(group["HarvestedEnergy_uJ"].sum()),
                "avg_latency_ms": float(group["Latency_ms"].mean()) if packets else float("nan"),
                "avg_power_w": float(group["Power"].mean()) if packets else float("nan"),
                "avg_voltage_v": float(group["Voltage"].mean()) if packets else float("nan"),
                "avg_current_a": float(group["Current"].mean()) if packets else float("nan"),
                "full_pct": mode_pct["FULL"],
                "normal_pct": mode_pct["NORMAL"],
                "light_pct": mode_pct["LIGHT"],
                "dominant_mode": mode_counts.idxmax() if packets else "n/a",
                "forgery_count": int(attack_counts.get("Forgery", 0)),
                "replay_count": int(attack_counts.get("Replay", 0)),
                "tampering_count": int(attack_counts.get("Tampering", 0)),
                "battery_remaining_pct": float(group["BatteryRemaining_pct"].mean()) if packets else float("nan"),
            }
        )
    return pd.DataFrame(rows)
