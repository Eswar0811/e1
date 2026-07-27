"""Testbed analytics (Phase C / C6).

Everything here is derived purely from one run's ``testbed_events`` rows
(:meth:`fog.database.testbed_repository.TestbedRepository.fetch_events`), so
:class:`TestbedAnalytics` can reconstruct a run's statistics later (``fog
testbed report <run_id>``) without re-running the simulation.

One bookkeeping detail worth knowing: a channel-level duplicate delivery
adds a *second* row sharing the same ``(node_id, sent_at)`` as the original
transmission. Rows with ``duplicate=False`` are therefore exactly "one row
per real transmission attempt" (delivered or dropped) — used for
delivery-ratio math — while auth/replay statistics intentionally include
duplicate rows too, since the fog node authenticates each arrival
independently.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from fog.analytics.statistics import DetectionMetrics

_SUCCESS = "AUTH_SUCCESS"
_REPLAY = "AUTH_REPLAY"


class TestbedAnalytics:
    """pandas-based aggregation over one scenario run's event log."""

    __test__ = False  # not a pytest test class despite the name prefix

    def __init__(self, events: list[dict]) -> None:
        self._df = pd.DataFrame(events)
        if not self._df.empty:
            for column in ("delivered", "corrupted", "duplicate", "out_of_order"):
                self._df[column] = self._df[column].astype(bool)

    @property
    def dataframe(self) -> pd.DataFrame:
        return self._df

    @property
    def is_empty(self) -> bool:
        return self._df.empty

    def _primary(self) -> pd.DataFrame:
        """One row per real transmission attempt (excludes duplicate deliveries)."""
        if self._df.empty:
            return self._df
        return self._df[~self._df["duplicate"]]

    def _delivered(self) -> pd.DataFrame:
        if self._df.empty:
            return self._df
        return self._df[self._df["delivered"]]

    # ------------------------------------------------------------------ #
    # Headline metrics
    # ------------------------------------------------------------------ #
    def packet_delivery_ratio(self) -> float:
        primary = self._primary()
        return float(primary["delivered"].mean()) if not primary.empty else 0.0

    def auth_success_rate(self) -> float:
        delivered = self._delivered()
        return float((delivered["auth_result"] == _SUCCESS).mean()) if not delivered.empty else 0.0

    def replay_detection_rate(self) -> float:
        delivered = self._delivered()
        replay_rows = delivered[delivered["ground_truth_attack"] == "replay"] if not delivered.empty else delivered
        if replay_rows.empty:
            return 0.0
        return float((replay_rows["auth_result"] == _REPLAY).mean())

    def detection_metrics(self) -> DetectionMetrics:
        """Precision/recall/F1/accuracy of the auth+replay pipeline vs. ground truth."""
        delivered = self._delivered()
        if delivered.empty:
            return DetectionMetrics(0, 0, 0, 0)
        is_attack = delivered["ground_truth_attack"].notna()
        is_accepted = delivered["auth_result"] == _SUCCESS
        return DetectionMetrics(
            true_positives=int((is_attack & ~is_accepted).sum()),
            false_negatives=int((is_attack & is_accepted).sum()),
            true_negatives=int((~is_attack & is_accepted).sum()),
            false_positives=int((~is_attack & ~is_accepted).sum()),
        )

    def latency_stats(self) -> dict[str, float]:
        delivered = self._delivered()
        series = delivered["latency_ms"].dropna() if not delivered.empty else pd.Series(dtype=float)
        if series.empty:
            return {"mean": 0.0, "p50": 0.0, "p95": 0.0, "p99": 0.0, "max": 0.0}
        return {
            "mean": float(series.mean()),
            "p50": float(series.quantile(0.50)),
            "p95": float(series.quantile(0.95)),
            "p99": float(series.quantile(0.99)),
            "max": float(series.max()),
        }

    def packet_loss_by_reason(self) -> pd.Series:
        if self._df.empty:
            return pd.Series(dtype=int)
        dropped = self._df[~self._df["delivered"]]
        return dropped["drop_reason"].value_counts()

    def packet_kind_breakdown(self) -> pd.Series:
        if self._df.empty:
            return pd.Series(dtype=int)
        return self._df["packet_kind"].value_counts()

    def auth_result_breakdown(self) -> pd.Series:
        delivered = self._delivered()
        if delivered.empty:
            return pd.Series(dtype=int)
        return delivered["auth_result"].value_counts()

    # ------------------------------------------------------------------ #
    # Per-node / time-series views
    # ------------------------------------------------------------------ #
    def node_activity(self) -> pd.DataFrame:
        if self._df.empty:
            return pd.DataFrame()
        primary = self._primary()
        grouped = primary.groupby("node_id").agg(
            sent=("id", "count"),
            delivered=("delivered", "sum"),
            avg_energy=("energy", "mean"),
        )
        auth_success = self._delivered().groupby("node_id")["auth_result"].apply(lambda s: (s == _SUCCESS).sum())
        grouped["auth_success"] = auth_success.reindex(grouped.index, fill_value=0)
        grouped["delivery_ratio"] = grouped["delivered"] / grouped["sent"].replace(0, np.nan)
        return grouped.reset_index().fillna(0.0)

    def energy_timeline(self) -> pd.DataFrame:
        if self._df.empty:
            return pd.DataFrame()
        primary = self._primary()
        return primary.sort_values("sent_at")[["sent_at", "node_id", "energy"]]

    def traffic_over_time(self, bucket_s: float = 5.0) -> pd.Series:
        primary = self._primary()
        if primary.empty:
            return pd.Series(dtype=int)
        bucket = (primary["sent_at"] // bucket_s) * bucket_s
        return bucket.value_counts().sort_index()

    # ------------------------------------------------------------------ #
    # Distributions
    # ------------------------------------------------------------------ #
    def histogram(self, column: str, bins: int = 20) -> tuple[np.ndarray, np.ndarray]:
        df = self._delivered() if column in ("latency_ms", "delay_ms") else self._df
        series = df[column].dropna() if not df.empty else pd.Series(dtype=float)
        if series.empty:
            return np.array([]), np.array([])
        counts, edges = np.histogram(series.to_numpy(), bins=bins)
        return counts, edges

    def cdf(self, column: str) -> tuple[np.ndarray, np.ndarray]:
        df = self._delivered() if column in ("latency_ms", "delay_ms") else self._df
        series = df[column].dropna().sort_values() if not df.empty else pd.Series(dtype=float)
        if series.empty:
            return np.array([]), np.array([])
        x = series.to_numpy()
        y = np.arange(1, len(x) + 1) / len(x)
        return x, y

    # ------------------------------------------------------------------ #
    # Everything a report needs in one call
    # ------------------------------------------------------------------ #
    def summary_table(self) -> dict[str, object]:
        detection = self.detection_metrics()
        latency = self.latency_stats()
        primary = self._primary()
        return {
            "total_transmissions": int(len(primary)),
            "total_events": int(len(self._df)),
            "packet_delivery_ratio": self.packet_delivery_ratio(),
            "auth_success_rate": self.auth_success_rate(),
            "replay_detection_rate": self.replay_detection_rate(),
            "detection_precision": detection.precision,
            "detection_recall": detection.recall,
            "detection_f1": detection.f1,
            "detection_accuracy": detection.accuracy,
            "latency_ms": latency,
            "packet_loss_by_reason": self.packet_loss_by_reason().to_dict(),
            "packet_kind_breakdown": self.packet_kind_breakdown().to_dict(),
            "auth_result_breakdown": self.auth_result_breakdown().to_dict(),
        }
