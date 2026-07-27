"""Aggregate statistics over the packet database, built on pandas.

Also computes detection-accuracy metrics against the simulator's ground-truth
attack labels (``ground_truth_attack``) — useful for evaluating EH-CLAP's
authentication/replay defenses in a publication-quality way, without needing
real hardware.
"""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from fog.database.repository import PacketRepository

_SUCCESS = "AUTH_SUCCESS"


@dataclass(slots=True)
class DetectionMetrics:
    true_positives: int  # attack injected, correctly rejected
    false_negatives: int  # attack injected, wrongly accepted
    true_negatives: int  # no attack, correctly accepted
    false_positives: int  # no attack, wrongly rejected

    @property
    def precision(self) -> float:
        denom = self.true_positives + self.false_positives
        return self.true_positives / denom if denom else 0.0

    @property
    def recall(self) -> float:
        denom = self.true_positives + self.false_negatives
        return self.true_positives / denom if denom else 0.0

    @property
    def accuracy(self) -> float:
        total = self.true_positives + self.false_negatives + self.true_negatives + self.false_positives
        correct = self.true_positives + self.true_negatives
        return correct / total if total else 0.0

    @property
    def f1(self) -> float:
        p, r = self.precision, self.recall
        return 2 * p * r / (p + r) if (p + r) else 0.0


class StatisticsEngine:
    """Wraps a snapshot of the ``packets`` table as a DataFrame for analysis."""

    def __init__(self, repository: PacketRepository) -> None:
        self._repo = repository

    def dataframe(self, limit: int | None = None) -> pd.DataFrame:
        rows = self._repo.fetch_recent(limit) if limit else self._repo.fetch_all()
        df = pd.DataFrame(rows)
        if not df.empty:
            df["created_at_dt"] = pd.to_datetime(df["created_at"], unit="s")
        return df

    def summary(self, limit: int | None = None) -> dict[str, object]:
        df = self.dataframe(limit)
        if df.empty:
            return {"total_packets": 0}
        return {
            "total_packets": len(df),
            "unique_nodes": int(df["node_id"].nunique()),
            "auth_result_counts": df["auth_result"].value_counts().to_dict(),
            "success_rate": float((df["auth_result"] == _SUCCESS).mean()),
            "avg_rssi": float(df["rssi"].mean()),
            "avg_snr": float(df["snr"].mean()),
            "avg_latency_ms": float(df["latency_ms"].mean()),
            "avg_energy": float(df["energy"].mean()) if df["energy"].notna().any() else None,
        }

    def per_node(self, limit: int | None = None) -> pd.DataFrame:
        df = self.dataframe(limit)
        if df.empty:
            return df
        grouped = df.groupby("node_id").agg(
            packets=("id", "count"),
            success_rate=("auth_result", lambda s: (s == _SUCCESS).mean()),
            avg_rssi=("rssi", "mean"),
            avg_snr=("snr", "mean"),
            avg_latency_ms=("latency_ms", "mean"),
            avg_energy=("energy", "mean"),
        )
        return grouped.reset_index()

    def packet_rate(self, limit: int | None = None, freq: str = "1s") -> pd.Series:
        df = self.dataframe(limit)
        if df.empty:
            return pd.Series(dtype=float)
        return df.set_index("created_at_dt").resample(freq).size()

    def detection_metrics(self, limit: int | None = None) -> DetectionMetrics:
        df = self.dataframe(limit)
        if df.empty:
            return DetectionMetrics(0, 0, 0, 0)
        is_attack = df["ground_truth_attack"].notna()
        is_accepted = df["auth_result"] == _SUCCESS
        return DetectionMetrics(
            true_positives=int((is_attack & ~is_accepted).sum()),
            false_negatives=int((is_attack & is_accepted).sum()),
            true_negatives=int((~is_attack & is_accepted).sum()),
            false_positives=int((~is_attack & ~is_accepted).sum()),
        )
