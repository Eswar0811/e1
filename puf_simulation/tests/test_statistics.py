from __future__ import annotations

import pandas as pd

from puf_simulation.statistics.engine import StatisticsEngine, export_csv, export_json, export_sqlite


def test_describe_matches_known_values():
    series = pd.Series([1.0, 2.0, 3.0, 4.0, 5.0])
    stats = StatisticsEngine.describe(series)
    assert stats.n == 5
    assert stats.mean == 3.0
    assert stats.median == 3.0
    assert stats.ci_low < stats.mean < stats.ci_high


def test_describe_empty_series_returns_nan():
    stats = StatisticsEngine.describe(pd.Series([], dtype=float))
    assert stats.n == 0


def test_success_probability_all_true():
    stats = StatisticsEngine.success_probability(pd.Series([True] * 10))
    assert stats.probability == 1.0
    assert stats.successes == 10


def test_success_probability_mixed():
    stats = StatisticsEngine.success_probability(pd.Series([True, True, False, True]))
    assert stats.n == 4
    assert stats.successes == 3
    assert stats.ci_low <= stats.probability <= stats.ci_high


def test_summarize_by_group_one_row_per_group():
    df = pd.DataFrame({"level": [0.0, 0.0, 0.1, 0.1], "value": [1.0, 2.0, 10.0, 12.0]})
    summary = StatisticsEngine.summarize_by_group(df, "level", "value")
    assert list(summary["level"]) == [0.0, 0.1]
    assert summary.loc[summary["level"] == 0.0, "mean"].item() == 1.5


def test_exports_write_files(tmp_path):
    df = pd.DataFrame({"a": [1, 2, 3], "b": [0.1, 0.2, 0.3]})
    csv_path = export_csv(df, tmp_path / "out.csv")
    json_path = export_json(df, tmp_path / "out.json")
    sqlite_path = export_sqlite(df, tmp_path / "out.sqlite")
    assert csv_path.exists() and json_path.exists() and sqlite_path.exists()

    import sqlite3

    conn = sqlite3.connect(sqlite_path)
    try:
        rows = conn.execute("SELECT COUNT(*) FROM results").fetchone()[0]
    finally:
        conn.close()
    assert rows == 3
