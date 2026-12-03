"""Schema introspection for SQLite databases.

All reads go through the guarded read-only connection, so introspection itself
cannot modify the user's database.
"""

from __future__ import annotations

import time
from typing import Any

from ..core.logging_setup import get_logger
from ..core.models import ColumnInfo, ForeignKeyInfo, IndexInfo, SchemaSnapshot, TableInfo
from ..security.guard import ReadOnlyDatabase, validate_database_file

log = get_logger("introspection")

COUNT_TIMEOUT_BUDGET_S = 2.0


def read_schema(
    path: str,
    *,
    include_row_counts: bool = True,
    timeout_s: float = 15.0,
) -> SchemaSnapshot:
    """Build a :class:`SchemaSnapshot` for the database at ``path``."""

    info = validate_database_file(path)
    snapshot = SchemaSnapshot(
        path=info["path"],
        file_size=info["size"],
        page_size=info["page_size"],
        page_count=info["page_count"],
        encoding=info["encoding"],
        user_version=info["user_version"],
        sqlite_version=info["sqlite_version"],
    )

    with ReadOnlyDatabase(path, timeout_s=timeout_s, max_rows=1) as database:
        connection = database.connection
        rows = connection.execute(
            "SELECT type, name, sql FROM sqlite_master "
            "WHERE type IN ('table','view') AND name NOT LIKE 'sqlite_%' ORDER BY name"
        ).fetchall()
        for kind, name, sql in rows:
            table = TableInfo(name=str(name), kind="view" if kind == "view" else "table", sql=str(sql or ""))
            table.columns = _columns(connection, table.name)
            if kind == "table":
                table.indexes = _indexes(connection, table.name)
                table.foreign_keys = _foreign_keys(connection, table.name)
            if include_row_counts:
                table.row_count = _row_count(connection, table.name)
            if kind == "view":
                snapshot.views.append(table)
            else:
                snapshot.tables.append(table)
    log.debug("schema %s: %s tables, %s views", path, len(snapshot.tables), len(snapshot.views))
    return snapshot


def _columns(connection, table: str) -> list[ColumnInfo]:
    try:
        rows = connection.execute(f"PRAGMA table_xinfo({_quote(table)})").fetchall()
    except Exception:  # pragma: no cover - very old SQLite
        rows = connection.execute(f"PRAGMA table_info({_quote(table)})").fetchall()
    columns: list[ColumnInfo] = []
    for row in rows:
        # table_xinfo: cid, name, type, notnull, dflt_value, pk, hidden
        hidden = bool(row[6]) if len(row) > 6 else False
        if hidden:
            continue
        columns.append(
            ColumnInfo(
                name=str(row[1]),
                type=str(row[2] or ""),
                not_null=bool(row[3]),
                default=row[4],
                primary_key=bool(row[5]),
                position=int(row[0]),
            )
        )
    return columns


def _indexes(connection, table: str) -> list[IndexInfo]:
    indexes: list[IndexInfo] = []
    try:
        rows = connection.execute(f"PRAGMA index_list({_quote(table)})").fetchall()
    except Exception:  # pragma: no cover
        return indexes
    for row in rows:
        name = str(row[1])
        unique = bool(row[2])
        origin = str(row[3]) if len(row) > 3 else ""
        partial = bool(row[4]) if len(row) > 4 else False
        index_columns = [
            str(info[2])
            for info in connection.execute(f"PRAGMA index_info({_quote(name)})").fetchall()
            if len(info) > 2
        ]
        indexes.append(
            IndexInfo(name=name, unique=unique, origin=origin, columns=index_columns, partial=partial)
        )
    return indexes


def _foreign_keys(connection, table: str) -> list[ForeignKeyInfo]:
    rows = connection.execute(f"PRAGMA foreign_key_list({_quote(table)})").fetchall()
    keys: list[ForeignKeyInfo] = []
    for row in rows:
        keys.append(
            ForeignKeyInfo(
                id=int(row[0]),
                column=str(row[3]),
                referenced_table=str(row[2]),
                referenced_column=str(row[4] or ""),
                on_update=str(row[5] or ""),
                on_delete=str(row[6] or ""),
            )
        )
    return keys


def _row_count(connection, table: str) -> int | None:
    start = time.monotonic()
    try:
        value = connection.execute(f"SELECT COUNT(*) FROM {_quote(table)}").fetchone()[0]
        if (time.monotonic() - start) > COUNT_TIMEOUT_BUDGET_S:
            log.debug("slow row count for %s", table)
        return int(value)
    except Exception as exc:
        log.debug("row count failed for %s: %s", table, exc)
        return None


def _quote(identifier: str) -> str:
    return '"' + identifier.replace('"', '""') + '"'


def table_preview(path: str, table: str, limit: int = 100, offset: int = 0) -> dict[str, Any]:
    """Fetch a page of rows from one table for the results explorer."""

    safe_table = _quote(table)
    with ReadOnlyDatabase(path, timeout_s=15, max_rows=limit) as database:
        columns, rows, truncated, elapsed_ms = database.execute(
            f"SELECT * FROM {safe_table} LIMIT {int(limit)} OFFSET {int(offset)}"
        )
    return {
        "columns": columns,
        "rows": rows,
        "truncated": truncated,
        "elapsed_ms": elapsed_ms,
        "table": table,
        "offset": offset,
    }


def database_overview(path: str) -> dict[str, Any]:
    """Small summary used by the workspace cards."""

    info = validate_database_file(path)
    with ReadOnlyDatabase(path, timeout_s=10, max_rows=1) as database:
        tables = database.fetch_tables()
        views = [
            row[0]
            for row in database.connection.execute(
                "SELECT name FROM sqlite_master WHERE type='view' ORDER BY name"
            ).fetchall()
        ]
        triggers = [
            row[0]
            for row in database.connection.execute(
                "SELECT name FROM sqlite_master WHERE type='trigger' ORDER BY name"
            ).fetchall()
        ]
        total_rows = 0
        for table in tables:
            try:
                total_rows += database.count_rows(table)
            except Exception:
                continue
    info.update(
        {
            "tables": tables,
            "views": views,
            "triggers": triggers,
            "total_rows": total_rows,
        }
    )
    return info
