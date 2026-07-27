"""Phase E9 -- export analytics tables to CSV, JSON, and SQLite.

Mirrors ``puf_simulation/statistics/engine.py``'s export helpers so the two
frameworks produce interchangeable artifacts. A convenience
:func:`export_simulation` writes the full trace, per-node metrics, and
fleet metrics in every format under one directory.
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pandas as pd

from energy_simulation.analytics.metrics import AnalyticsEngine
from energy_simulation.simulator.engine import SimulationResult


def export_csv(df: pd.DataFrame, path: Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(path, index=False)
    return path


def export_json(df: pd.DataFrame, path: Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(json.loads(df.to_json(orient="records")), indent=2), encoding="utf-8")
    return path


def export_sqlite(df: pd.DataFrame, path: Path, table: str = "records") -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    # sqlite3.Connection's context manager only manages the transaction, not
    # the connection -- close explicitly to avoid leaking a file handle.
    conn = sqlite3.connect(path)
    try:
        df.to_sql(table, conn, if_exists="replace", index=False)
        conn.commit()
    finally:
        conn.close()
    return path


def export_dict_json(data: dict, path: Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")
    return path


def export_simulation(result: SimulationResult, out_dir: Path) -> list[Path]:
    """Write the trace (CSV/JSON/SQLite), per-node metrics, and fleet metrics."""
    out_dir = Path(out_dir)
    engine = AnalyticsEngine(result)
    trace = engine.records_dataframe()
    node_metrics = engine.node_metrics_dataframe()
    fleet = engine.fleet_metrics()

    written = [
        export_csv(trace, out_dir / "trace.csv"),
        export_sqlite(trace, out_dir / "trace.sqlite", table="records"),
        export_csv(node_metrics, out_dir / "node_metrics.csv"),
        export_json(node_metrics, out_dir / "node_metrics.json"),
        export_dict_json(fleet, out_dir / "fleet_metrics.json"),
    ]
    return written
