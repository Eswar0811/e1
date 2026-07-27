"""Phase E9 -- analytics engine.

Turns a :class:`~energy_simulation.simulator.engine.SimulationResult` into:

* ``records_dataframe`` -- the full per-timestep, per-node trace as a tidy
  DataFrame (the shape every plot consumes);
* ``node_metrics`` / ``fleet_metrics`` -- the scalar KPIs required by Phase E9
  (harvested/consumed/remaining energy, auth success rate, packet delivery
  rate, average sleep time, node lifetime, recharge cycles, energy-utilization
  efficiency, packet latency).

Nothing here knows whether the trace came from a synthetic run or measured
hardware -- the same DataFrame schema drives both.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass

import numpy as np
import pandas as pd

from energy_simulation.core.math_utils import wilson_score_interval
from energy_simulation.core.models import NodeResult, NodeState
from energy_simulation.simulator.engine import SimulationResult


@dataclass(slots=True)
class NodeMetrics:
    node_id: int
    harvested_energy_j: float
    consumed_energy_j: float
    remaining_energy_j: float
    auth_attempts: int
    auth_successes: int
    auth_success_rate: float
    auth_success_ci_low: float
    auth_success_ci_high: float
    packets_created: int
    packets_delivered: int
    packet_delivery_rate: float
    mean_latency_s: float
    p95_latency_s: float
    average_sleep_fraction: float
    mean_soc: float
    min_soc: float
    lifetime_s: float
    recharge_cycles: int
    brownouts: int
    energy_utilization: float
    average_reserve_soc: float


def _node_records_df(result: NodeResult) -> pd.DataFrame:
    return pd.DataFrame([r.to_row() for r in result.records])


def compute_node_metrics(result: NodeResult) -> NodeMetrics:
    df = _node_records_df(result)
    n = len(df)

    latencies = np.asarray(
        [p.latency_s() for p in result.delivered_packets if p.latency_s() is not None], dtype=np.float64
    )
    success_rate = (result.auth_successes / result.auth_attempts) if result.auth_attempts else float("nan")
    ci_low, ci_high = wilson_score_interval(result.auth_successes, result.auth_attempts)
    delivery_rate = (result.packets_delivered / result.packets_created) if result.packets_created else float("nan")
    sleep_fraction = float((df["state"] == str(NodeState.SLEEP)).mean()) if n else float("nan")
    # Energy-utilization efficiency: fraction of harvested energy actually put
    # to work (consumed) rather than lost to leakage / storage overflow.
    utilization = (result.total_consumed_j / result.total_harvested_j) if result.total_harvested_j > 0 else float("nan")

    return NodeMetrics(
        node_id=result.node_id,
        harvested_energy_j=result.total_harvested_j,
        consumed_energy_j=result.total_consumed_j,
        remaining_energy_j=float(df["stored_energy_j"].iloc[-1]) if n else float("nan"),
        auth_attempts=result.auth_attempts,
        auth_successes=result.auth_successes,
        auth_success_rate=success_rate,
        auth_success_ci_low=ci_low,
        auth_success_ci_high=ci_high,
        packets_created=result.packets_created,
        packets_delivered=result.packets_delivered,
        packet_delivery_rate=delivery_rate,
        mean_latency_s=float(np.mean(latencies)) if latencies.size else float("nan"),
        p95_latency_s=float(np.percentile(latencies, 95)) if latencies.size else float("nan"),
        average_sleep_fraction=sleep_fraction,
        mean_soc=float(df["soc"].mean()) if n else float("nan"),
        min_soc=float(df["soc"].min()) if n else float("nan"),
        lifetime_s=result.lifetime_s if result.lifetime_s is not None else float("nan"),
        recharge_cycles=result.recharge_cycles,
        brownouts=result.brownouts,
        energy_utilization=utilization,
        average_reserve_soc=float(df["soc"].mean()) if n else float("nan"),
    )


class AnalyticsEngine:
    """Aggregates node traces and metrics across a whole simulation."""

    def __init__(self, result: SimulationResult) -> None:
        self.result = result

    def records_dataframe(self) -> pd.DataFrame:
        frames = [_node_records_df(nr) for nr in self.result.node_results]
        return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()

    def node_metrics(self) -> list[NodeMetrics]:
        return [compute_node_metrics(nr) for nr in self.result.node_results]

    def node_metrics_dataframe(self) -> pd.DataFrame:
        return pd.DataFrame([asdict(m) for m in self.node_metrics()])

    @staticmethod
    def _safe_mean(values: list[float]) -> float:
        """Mean over finite values only; NaN if none are finite (no warning)."""
        finite = [v for v in values if np.isfinite(v)]
        return float(np.mean(finite)) if finite else float("nan")

    def fleet_metrics(self) -> dict[str, float]:
        """Fleet-wide aggregate KPIs across all nodes."""
        metrics = self.node_metrics()
        if not metrics:
            return {}
        total_created = sum(m.packets_created for m in metrics)
        total_delivered = sum(m.packets_delivered for m in metrics)
        total_attempts = sum(m.auth_attempts for m in metrics)
        total_success = sum(m.auth_successes for m in metrics)
        return {
            "num_nodes": float(len(metrics)),
            "total_harvested_j": float(sum(m.harvested_energy_j for m in metrics)),
            "total_consumed_j": float(sum(m.consumed_energy_j for m in metrics)),
            "total_remaining_j": float(sum(m.remaining_energy_j for m in metrics)),
            "fleet_packet_delivery_rate": (total_delivered / total_created) if total_created else float("nan"),
            "fleet_auth_success_rate": (total_success / total_attempts) if total_attempts else float("nan"),
            "mean_node_lifetime_s": self._safe_mean([m.lifetime_s for m in metrics]),
            "mean_recharge_cycles": float(np.mean([m.recharge_cycles for m in metrics])),
            "total_brownouts": float(sum(m.brownouts for m in metrics)),
            "mean_energy_utilization": self._safe_mean([m.energy_utilization for m in metrics]),
            "mean_reserve_soc": self._safe_mean([m.average_reserve_soc for m in metrics]),
            "mean_sleep_fraction": self._safe_mean([m.average_sleep_fraction for m in metrics]),
        }
