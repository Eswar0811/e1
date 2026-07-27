"""Phase H4 -- CSV logging of every authentication decision.

One row per received packet: identity fields, the RF prediction, the energy
reading, the fused decision, and a Phase H6 latency breakdown. An optional
``ground_truth_attack`` column (populated only when the upstream source is
``fog``'s simulator/testbed, via ``Packet.metadata.ground_truth_attack``) lets
:mod:`authentication.statistics` compute False Accept/Reject Rate -- it is
``""`` for real deployments, where no ground truth exists.
"""

from __future__ import annotations

import csv
import time
from pathlib import Path
from typing import TextIO

FIELDS = (
    "timestamp",
    "packet_number",
    "device_id",
    "predicted_node",
    "confidence",
    "authentication_mode",
    "voltage_v",
    "current_a",
    "power_w",
    "authentication_result",
    "capture_latency_ms",
    "preprocessing_latency_ms",
    "inference_latency_ms",
    "authentication_latency_ms",
    "latency_ms",
    "reason",
    "ground_truth_attack",
)


class DecisionLogger:
    """Appends one CSV row per decision; writes the header once per file."""

    def __init__(self, csv_path: str | Path) -> None:
        self.path = Path(csv_path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        is_new = not self.path.exists() or self.path.stat().st_size == 0
        self._file: TextIO = self.path.open("a", newline="", encoding="utf-8")
        self._writer = csv.DictWriter(self._file, fieldnames=FIELDS)
        if is_new:
            self._writer.writeheader()
            self._file.flush()

    def log(
        self,
        *,
        packet_number: int,
        device_id: int,
        predicted_node: str | None,
        confidence: float | None,
        authentication_mode: str,
        voltage_v: float | None,
        current_a: float | None,
        power_w: float | None,
        authentication_result: str,
        latency_ms: float,
        reason: str = "",
        capture_latency_ms: float = 0.0,
        preprocessing_latency_ms: float = 0.0,
        inference_latency_ms: float = 0.0,
        authentication_latency_ms: float = 0.0,
        ground_truth_attack: str | None = None,
        timestamp: float | None = None,
    ) -> None:
        row = {
            "timestamp": timestamp if timestamp is not None else time.time(),
            "packet_number": packet_number,
            "device_id": device_id,
            "predicted_node": predicted_node if predicted_node is not None else "",
            "confidence": confidence if confidence is not None else "",
            "authentication_mode": authentication_mode,
            "voltage_v": voltage_v if voltage_v is not None else "",
            "current_a": current_a if current_a is not None else "",
            "power_w": power_w if power_w is not None else "",
            "authentication_result": authentication_result,
            "capture_latency_ms": capture_latency_ms,
            "preprocessing_latency_ms": preprocessing_latency_ms,
            "inference_latency_ms": inference_latency_ms,
            "authentication_latency_ms": authentication_latency_ms,
            "latency_ms": latency_ms,
            "reason": reason,
            "ground_truth_attack": ground_truth_attack if ground_truth_attack is not None else "",
        }
        self._writer.writerow(row)
        self._file.flush()

    def close(self) -> None:
        self._file.close()

    def __enter__(self) -> DecisionLogger:
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()
