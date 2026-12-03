"""NEXUS's own metadata database: query history and saved queries.

This is completely separate from the user's read-only databases; it stores only
NEXUS metadata and never contains user table data.
"""

from __future__ import annotations

import sqlite3
import threading
import time
from pathlib import Path
from typing import Any

from ..core.logging_setup import get_logger
from ..core.models import QueryHistoryEntry

log = get_logger("metadata")

SCHEMA = """
CREATE TABLE IF NOT EXISTS query_history (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    ts          REAL NOT NULL,
    database    TEXT NOT NULL DEFAULT '',
    sql         TEXT NOT NULL,
    duration_ms REAL NOT NULL DEFAULT 0,
    row_count   INTEGER NOT NULL DEFAULT 0,
    status      TEXT NOT NULL DEFAULT 'ok',
    error       TEXT NOT NULL DEFAULT ''
);

CREATE INDEX IF NOT EXISTS idx_history_ts ON query_history (ts DESC);

CREATE TABLE IF NOT EXISTS saved_queries (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    name       TEXT NOT NULL,
    database   TEXT NOT NULL DEFAULT '',
    sql        TEXT NOT NULL,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);
"""


class MetadataStore:
    """Thread-safe store for history and saved queries."""

    def __init__(self, path: Path | str) -> None:
        self._path = Path(path)
        self._lock = threading.RLock()
        self._local = threading.local()
        self._initialise()

    def _connection(self) -> sqlite3.Connection:
        connection = getattr(self._local, "connection", None)
        if connection is None:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            connection = sqlite3.connect(str(self._path), timeout=10.0, check_same_thread=False)
            connection.row_factory = sqlite3.Row
            connection.execute("PRAGMA journal_mode=WAL")
            connection.execute("PRAGMA synchronous=NORMAL")
            self._local.connection = connection
        return connection

    def _initialise(self) -> None:
        with self._lock:
            connection = self._connection()
            connection.executescript(SCHEMA)
            connection.commit()

    def close(self) -> None:
        connection = getattr(self._local, "connection", None)
        if connection is not None:
            try:
                connection.close()
            finally:
                self._local.connection = None

    # ---------------------------------------------------------------- history
    def add_history(self, entry: QueryHistoryEntry) -> int:
        with self._lock:
            connection = self._connection()
            cursor = connection.execute(
                "INSERT INTO query_history (ts, database, sql, duration_ms, row_count, status, error) "
                "VALUES (?,?,?,?,?,?,?)",
                (
                    entry.ts or time.time(),
                    entry.database,
                    entry.sql,
                    float(entry.duration_ms),
                    int(entry.row_count),
                    entry.status,
                    entry.error,
                ),
            )
            connection.commit()
            return int(cursor.lastrowid)

    def list_history(self, limit: int = 300, search: str = "") -> list[QueryHistoryEntry]:
        query = "SELECT * FROM query_history"
        params: list[Any] = []
        if search:
            query += " WHERE sql LIKE ? OR database LIKE ?"
            params.extend([f"%{search}%", f"%{search}%"])
        query += " ORDER BY ts DESC LIMIT ?"
        params.append(int(limit))
        rows = self._connection().execute(query, params).fetchall()
        return [
            QueryHistoryEntry(
                id=int(row["id"]),
                ts=float(row["ts"]),
                database=str(row["database"]),
                sql=str(row["sql"]),
                duration_ms=float(row["duration_ms"]),
                row_count=int(row["row_count"]),
                status=str(row["status"]),
                error=str(row["error"]),
                saved=False,
            )
            for row in rows
        ]

    def delete_history(self, entry_id: int) -> int:
        with self._lock:
            connection = self._connection()
            cursor = connection.execute("DELETE FROM query_history WHERE id=?", (entry_id,))
            connection.commit()
            return cursor.rowcount

    def clear_history(self) -> int:
        with self._lock:
            connection = self._connection()
            cursor = connection.execute("DELETE FROM query_history")
            connection.commit()
            return cursor.rowcount

    def history_stats(self) -> dict[str, Any]:
        row = self._connection().execute(
            "SELECT COUNT(*) AS total, "
            "SUM(CASE WHEN status='ok' THEN 1 ELSE 0 END) AS ok, "
            "SUM(CASE WHEN status<>'ok' THEN 1 ELSE 0 END) AS failed, "
            "AVG(duration_ms) AS avg_ms "
            "FROM query_history"
        ).fetchone()
        return {
            "total": int(row["total"] or 0),
            "ok": int(row["ok"] or 0),
            "failed": int(row["failed"] or 0),
            "avg_ms": float(row["avg_ms"] or 0.0),
        }

    # ------------------------------------------------------------ saved queries
    def save_query(self, name: str, database: str, sql: str) -> int:
        now = time.time()
        with self._lock:
            connection = self._connection()
            cursor = connection.execute(
                "INSERT INTO saved_queries (name, database, sql, created_at, updated_at) VALUES (?,?,?,?,?)",
                (name.strip() or "Untitled query", database, sql, now, now),
            )
            connection.commit()
            return int(cursor.lastrowid)

    def update_saved_query(self, query_id: int, name: str, sql: str) -> None:
        with self._lock:
            connection = self._connection()
            connection.execute(
                "UPDATE saved_queries SET name=?, sql=?, updated_at=? WHERE id=?",
                (name.strip() or "Untitled query", sql, time.time(), query_id),
            )
            connection.commit()

    def list_saved(self) -> list[dict[str, Any]]:
        rows = self._connection().execute("SELECT * FROM saved_queries ORDER BY updated_at DESC").fetchall()
        return [dict(row) for row in rows]

    def delete_saved(self, query_id: int) -> int:
        with self._lock:
            connection = self._connection()
            cursor = connection.execute("DELETE FROM saved_queries WHERE id=?", (query_id,))
            connection.commit()
            return cursor.rowcount
