"""Phase H7 -- authentication statistics over the Phase H4 decision CSV.

Mirrors ``fog.analytics.statistics.StatisticsEngine``/``DetectionMetrics``
(pandas over a tabular snapshot, `.precision`/`.recall`/`.f1` derived
properties) rather than duplicating that accept/reject-rate math against a
different backing store: this one reads the CSV
:class:`~authentication.decision_logger.DecisionLogger` writes instead of
fog's sqlite ``packets`` table, since the two pipelines log independently.

False Accept/Reject Rate need a ground-truth label of "was this packet
actually an attack", which only exists when the upstream traffic came from
``fog``'s simulator/testbed (``Packet.metadata.ground_truth_attack``,
threaded through by ``receiver/live_receiver.py``). In a real deployment
that column is always empty and FAR/FRR are reported as ``None``.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pandas as pd

_ACCEPT = "ACCEPT"


@dataclass(slots=True)
class DetectionRates:
    """Attack-detection accuracy against ``ground_truth_attack`` labels.

    Only meaningful when at least one row in the decision log carries a
    non-empty ``ground_truth_attack`` (i.e. simulated/testbed traffic with
    known labels); ``has_ground_truth`` is False for a pure real-deployment
    log, and every rate is then ``None``.
    """

    has_ground_truth: bool
    total_attacks: int = 0
    total_legitimate: int = 0
    false_accepts: int = 0
    false_rejects: int = 0

    @property
    def false_accept_rate(self) -> float | None:
        if not self.has_ground_truth or self.total_attacks == 0:
            return None
        return self.false_accepts / self.total_attacks

    @property
    def false_reject_rate(self) -> float | None:
        if not self.has_ground_truth or self.total_legitimate == 0:
            return None
        return self.false_rejects / self.total_legitimate


class AuthenticationStatistics:
    """Wraps a snapshot of the decision CSV as a DataFrame for analysis."""

    def __init__(self, csv_path: str | Path) -> None:
        self.path = Path(csv_path)

    def dataframe(self) -> pd.DataFrame:
        if not self.path.exists() or self.path.stat().st_size == 0:
            return pd.DataFrame()
        df = pd.read_csv(self.path)
        if not df.empty:
            df["accepted"] = df["authentication_result"] == _ACCEPT
        return df

    def summary(self) -> dict[str, object]:
        df = self.dataframe()
        if df.empty:
            return {
                "total_packets": 0,
                "accepted": 0,
                "rejected": 0,
                "accept_rate": None,
                "avg_confidence": None,
                "avg_latency_ms": None,
            }
        confidence = pd.to_numeric(df["confidence"], errors="coerce")
        return {
            "total_packets": len(df),
            "accepted": int(df["accepted"].sum()),
            "rejected": int((~df["accepted"]).sum()),
            "accept_rate": float(df["accepted"].mean()),
            "avg_confidence": float(confidence.mean()) if confidence.notna().any() else None,
            "avg_latency_ms": float(df["latency_ms"].mean()),
            "avg_capture_latency_ms": float(df["capture_latency_ms"].mean()),
            "avg_preprocessing_latency_ms": float(df["preprocessing_latency_ms"].mean()),
            "avg_inference_latency_ms": float(df["inference_latency_ms"].mean()),
        }

    def per_node(self) -> pd.DataFrame:
        df = self.dataframe()
        if df.empty:
            return df
        confidence = pd.to_numeric(df["confidence"], errors="coerce")
        df = df.assign(_confidence_numeric=confidence)
        grouped = df.groupby("device_id").agg(
            packets=("device_id", "count"),
            accept_rate=("accepted", "mean"),
            avg_confidence=("_confidence_numeric", "mean"),
            avg_latency_ms=("latency_ms", "mean"),
        )
        return grouped.reset_index()

    def detection_rates(self) -> DetectionRates:
        df = self.dataframe()
        if df.empty or "ground_truth_attack" not in df.columns:
            return DetectionRates(has_ground_truth=False)
        labels = df["ground_truth_attack"].fillna("").astype(str)
        has_ground_truth = bool((labels != "").any())
        if not has_ground_truth:
            return DetectionRates(has_ground_truth=False)

        is_attack = labels != ""
        accepted = df["accepted"]
        return DetectionRates(
            has_ground_truth=True,
            total_attacks=int(is_attack.sum()),
            total_legitimate=int((~is_attack).sum()),
            false_accepts=int((is_attack & accepted).sum()),
            false_rejects=int((~is_attack & ~accepted).sum()),
        )
