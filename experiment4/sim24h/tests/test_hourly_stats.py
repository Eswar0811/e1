from __future__ import annotations

import pandas as pd

from experiment4.sim24h.hourly_stats import compute_hourly_stats

_COLUMNS = [
    "PacketID",
    "Timestamp",
    "Hour",
    "Node",
    "Voltage",
    "Current",
    "Power",
    "Mode",
    "Latency_ms",
    "Energy_uJ",
    "Success",
    "RSSI",
    "SNR",
    "Reason",
    "AttackType",
    "HarvestedEnergy_uJ",
    "BatteryRemaining_J",
    "BatteryRemaining_pct",
]


def _row(**overrides) -> dict:
    row = {
        "PacketID": 1,
        "Timestamp": 0.0,
        "Hour": 0.0,
        "Node": 1,
        "Voltage": 4.0,
        "Current": 0.02,
        "Power": 0.08,
        "Mode": "FULL",
        "Latency_ms": 1.0,
        "Energy_uJ": 100.0,
        "Success": 1,
        "RSSI": -80.0,
        "SNR": 5.0,
        "Reason": "ok",
        "AttackType": "Normal",
        "HarvestedEnergy_uJ": 500.0,
        "BatteryRemaining_J": 0.5,
        "BatteryRemaining_pct": 80.0,
    }
    row.update(overrides)
    return row


def test_hourly_stats_has_24_rows_covering_every_hour():
    df = pd.DataFrame([_row(Hour=1.5)])
    hourly = compute_hourly_stats(df)
    assert len(hourly) == 24
    assert list(hourly["hour"]) == list(range(24))


def test_empty_hour_reports_zero_packets_and_nan_rates():
    df = pd.DataFrame([_row(Hour=0.5)])
    hourly = compute_hourly_stats(df)
    empty_hour = hourly[hourly["hour"] == 5].iloc[0]
    assert empty_hour["packets"] == 0
    assert pd.isna(empty_hour["success_rate_pct"])


def test_success_and_energy_aggregation():
    df = pd.DataFrame(
        [
            _row(PacketID=1, Hour=2.1, Success=1, Energy_uJ=100.0, Mode="FULL"),
            _row(PacketID=2, Hour=2.9, Success=0, Energy_uJ=10.0, Mode="NORMAL", Reason="rejected"),
        ]
    )
    hourly = compute_hourly_stats(df)
    row = hourly[hourly["hour"] == 2].iloc[0]
    assert row["packets"] == 2
    assert row["success"] == 1
    assert row["failure"] == 1
    assert row["success_rate_pct"] == 50.0
    assert row["energy_consumed_uj"] == 110.0
    assert row["full_pct"] == 50.0
    assert row["normal_pct"] == 50.0
    assert row["light_pct"] == 0.0


def test_attack_counts_per_hour():
    df = pd.DataFrame(
        [
            _row(PacketID=1, Hour=3.0, AttackType="Forgery"),
            _row(PacketID=2, Hour=3.0, AttackType="Replay"),
            _row(PacketID=3, Hour=3.0, AttackType="Tampering"),
            _row(PacketID=4, Hour=3.0, AttackType="Tampering"),
        ]
    )
    hourly = compute_hourly_stats(df)
    row = hourly[hourly["hour"] == 3].iloc[0]
    assert row["forgery_count"] == 1
    assert row["replay_count"] == 1
    assert row["tampering_count"] == 2
