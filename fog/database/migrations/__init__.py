"""SQLite schema migrations for the testbed's tables.

Each numbered ``NNNN_description.sql`` file in this directory is one
migration, applied at most once (tracked in ``schema_migrations``) and in
ascending version order via :func:`apply_migrations`. This is strictly
additive — it never touches the ``packets`` table owned by
:mod:`fog.database.repository`, so the existing hardware pipeline is
unaffected.
"""

from __future__ import annotations

import re
import sqlite3
import time
from pathlib import Path

_MIGRATIONS_DIR = Path(__file__).resolve().parent
_FILENAME_RE = re.compile(r"^(\d{4})_.+\.sql$")

_TRACKING_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS schema_migrations (
    version    INTEGER PRIMARY KEY,
    name       TEXT NOT NULL,
    applied_at REAL NOT NULL
);
"""


def discover_migrations() -> list[tuple[int, str, Path]]:
    """Return every migration file as ``(version, name, path)``, version-sorted."""
    migrations: list[tuple[int, str, Path]] = []
    for path in _MIGRATIONS_DIR.glob("*.sql"):
        match = _FILENAME_RE.match(path.name)
        if not match:
            continue
        migrations.append((int(match.group(1)), path.stem, path))
    return sorted(migrations, key=lambda item: item[0])


def apply_migrations(conn: sqlite3.Connection) -> list[int]:
    """Apply every migration not yet recorded in ``schema_migrations``.

    Returns the version numbers newly applied (empty if already current).
    Idempotent and safe to call on every connect.
    """
    conn.executescript(_TRACKING_TABLE_SQL)
    applied_versions = {row[0] for row in conn.execute("SELECT version FROM schema_migrations")}

    newly_applied: list[int] = []
    for version, name, path in discover_migrations():
        if version in applied_versions:
            continue
        conn.executescript(path.read_text(encoding="utf-8"))
        conn.execute(
            "INSERT INTO schema_migrations (version, name, applied_at) VALUES (?, ?, ?)",
            (version, name, time.time()),
        )
        newly_applied.append(version)
    conn.commit()
    return newly_applied
