"""Tests for fog.database.migrations."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from fog.database.migrations import apply_migrations, discover_migrations


def test_discover_migrations_are_version_sorted_and_nonempty():
    migrations = discover_migrations()
    assert len(migrations) >= 2
    versions = [version for version, _, _ in migrations]
    assert versions == sorted(versions)


def test_apply_migrations_creates_expected_tables(tmp_path: Path):
    conn = sqlite3.connect(str(tmp_path / "t.db"))
    applied = apply_migrations(conn)
    assert applied  # at least one migration ran

    tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert "scenario_runs" in tables
    assert "testbed_events" in tables
    assert "schema_migrations" in tables
    conn.close()


def test_apply_migrations_is_idempotent(tmp_path: Path):
    conn = sqlite3.connect(str(tmp_path / "t.db"))
    first = apply_migrations(conn)
    second = apply_migrations(conn)
    assert first
    assert second == []  # nothing new to apply the second time
    conn.close()
