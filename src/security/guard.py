"""Read-only, sandboxed access to user SQLite databases.

Security model
--------------
NEXUS treats every database the user opens as hostile input.  Three independent
controls are applied instead of a SQL keyword blacklist:

1. **Filesystem-level**: the database is opened through a ``file:...?mode=ro`` URI,
   so SQLite itself cannot create, write or truncate the file.
2. **Connection-level**: ``PRAGMA query_only=ON`` tells SQLite to reject any
   statement that would modify the database.
3. **Statement-level**: an authorizer callback is installed that permits only
   ``SELECT``, column reads, read-only PRAGMAs and safe scalar functions.  It
   denies every write opcode, ``ATTACH``/``DETACH``, schema changes and dangerous
   functions such as ``load_extension``/``readfile``/``writefile``.

On top of that, execution enforces a wall-clock timeout, cooperative
cancellation and a hard row cap so a query can never exhaust memory.

None of these make arbitrary SQL "safe to author" — they make it safe to *run*
against a database the user chose, which is the actual threat model.
"""

from __future__ import annotations

import os
import re
import sqlite3
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

SQLITE_HEADER = b"SQLite format 3\x00"

ALLOWED_ACTIONS = {
    sqlite3.SQLITE_SELECT,
    sqlite3.SQLITE_READ,
    sqlite3.SQLITE_FUNCTION,
    sqlite3.SQLITE_RECURSIVE,
    sqlite3.SQLITE_PRAGMA,
}

#: PRAGMAs that only report information.  Anything else (journal_mode, writable_schema,
#: foreign_keys, …) is refused because it can mutate connection or database state.
READ_ONLY_PRAGMAS = {
    "table_info",
    "table_xinfo",
    "table_list",
    "index_list",
    "index_info",
    "index_xinfo",
    "foreign_key_list",
    "foreign_key_check",
    "database_list",
    "collation_list",
    "compile_options",
    "page_count",
    "page_size",
    "schema_version",
    "user_version",
    "freelist_count",
    "encoding",
    "data_version",
    "quick_check",
    "integrity_check",
}

#: Functions that can touch the filesystem, load native code or escape the sandbox.
DANGEROUS_FUNCTIONS = {
    "load_extension",
    "readfile",
    "writefile",
    "edit",
    "zipfile",
    "fsdir",
    "eval",
    "fts3_tokenizer",
    "sqlite_compileoption_get",
    "readfile_ext",
}

WRITE_ACTIONS = {
    sqlite3.SQLITE_CREATE_TEMP_INDEX: "CREATE TEMP INDEX",
    sqlite3.SQLITE_CREATE_TEMP_TABLE: "CREATE TEMP TABLE",
    sqlite3.SQLITE_CREATE_TEMP_TRIGGER: "CREATE TEMP TRIGGER",
    sqlite3.SQLITE_CREATE_TEMP_VIEW: "CREATE TEMP VIEW",
    sqlite3.SQLITE_DROP_TEMP_INDEX: "DROP TEMP INDEX",
    sqlite3.SQLITE_DROP_TEMP_TABLE: "DROP TEMP TABLE",
    sqlite3.SQLITE_DROP_TEMP_TRIGGER: "DROP TEMP TRIGGER",
    sqlite3.SQLITE_DROP_TEMP_VIEW: "DROP TEMP VIEW",
    getattr(sqlite3, "SQLITE_CREATE_PROCEDURE", 100): "CREATE PROCEDURE",
    getattr(sqlite3, "SQLITE_DROP_PROCEDURE", 101): "DROP PROCEDURE",
    sqlite3.SQLITE_INSERT: "INSERT",
    sqlite3.SQLITE_UPDATE: "UPDATE",
    sqlite3.SQLITE_DELETE: "DELETE",
    getattr(sqlite3, "SQLITE_ALTER_TABLE", 26): "ALTER TABLE",
    sqlite3.SQLITE_CREATE_TABLE: "CREATE TABLE",
    sqlite3.SQLITE_CREATE_INDEX: "CREATE INDEX",
    sqlite3.SQLITE_CREATE_VIEW: "CREATE VIEW",
    sqlite3.SQLITE_CREATE_TRIGGER: "CREATE TRIGGER",
    sqlite3.SQLITE_DROP_TABLE: "DROP TABLE",
    sqlite3.SQLITE_DROP_INDEX: "DROP INDEX",
    sqlite3.SQLITE_DROP_VIEW: "DROP VIEW",
    sqlite3.SQLITE_DROP_TRIGGER: "DROP TRIGGER",
    sqlite3.SQLITE_ATTACH: "ATTACH",
    sqlite3.SQLITE_DETACH: "DETACH",
    sqlite3.SQLITE_REINDEX: "REINDEX",
    sqlite3.SQLITE_ANALYZE: "ANALYZE",
    getattr(sqlite3, "SQLITE_CREATE_VTABLE", 30): "CREATE VIRTUAL TABLE",
    getattr(sqlite3, "SQLITE_DROP_VTABLE", 31): "DROP VIRTUAL TABLE",
    getattr(sqlite3, "SQLITE_PRAGMA", 19): "PRAGMA",  # refined in the callback
}


class DatabaseValidationError(RuntimeError):
    """Raised when a file is not a usable SQLite database."""


class UnsafeQueryError(RuntimeError):
    """Raised when a statement is rejected by the read-only authorizer."""


class QueryTimeoutError(RuntimeError):
    """Raised when a query exceeds its configured execution budget."""


class QueryCancelledError(RuntimeError):
    """Raised when the user cancels a running query."""


def validate_database_file(path: str | os.PathLike[str]) -> dict[str, Any]:
    """Check that ``path`` looks like a healthy SQLite database.

    Returns metadata for the workspace card.  Raises
    :class:`DatabaseValidationError` with a precise reason otherwise.
    """

    file_path = Path(path)
    if not file_path.exists():
        raise DatabaseValidationError(f"File does not exist: {file_path}")
    if not file_path.is_file():
        raise DatabaseValidationError(f"Not a regular file: {file_path}")
    size = file_path.stat().st_size
    if size < 512:
        raise DatabaseValidationError("File is too small to be a SQLite database.")
    try:
        with file_path.open("rb") as handle:
            header = handle.read(16)
    except OSError as exc:
        raise DatabaseValidationError(f"Cannot read file: {exc}") from exc
    if header != SQLITE_HEADER:
        raise DatabaseValidationError(
            "Not a SQLite database (missing 'SQLite format 3' header). "
            "NEXUS only opens SQLite .db/.sqlite/.sqlite3 files."
        )

    uri = f"{file_path.resolve().as_uri()}?mode=ro"
    try:
        connection = sqlite3.connect(uri, uri=True, timeout=5.0)
    except sqlite3.Error as exc:
        raise DatabaseValidationError(f"SQLite refused to open the file: {exc}") from exc
    try:
        try:
            connection.execute("SELECT count(*) FROM sqlite_master").fetchone()
            status = connection.execute("PRAGMA quick_check(1)").fetchone()
        except sqlite3.DatabaseError as exc:
            raise DatabaseValidationError(f"Database is malformed or encrypted: {exc}") from exc
        if not status or str(status[0]).lower() != "ok":
            raise DatabaseValidationError(f"Database failed integrity check: {status}")
        page_size = _scalar(connection, "PRAGMA page_size", 0)
        page_count = _scalar(connection, "PRAGMA page_count", 0)
        encoding = _scalar(connection, "PRAGMA encoding", "UTF-8")
        user_version = _scalar(connection, "PRAGMA user_version", 0)
        tables = connection.execute(
            "SELECT count(*) FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
        ).fetchone()[0]
        return {
            "path": str(file_path.resolve()),
            "size": size,
            "page_size": int(page_size or 0),
            "page_count": int(page_count or 0),
            "encoding": str(encoding),
            "user_version": int(user_version or 0),
            "table_count": int(tables),
            "sqlite_version": sqlite3.sqlite_version,
        }
    finally:
        connection.close()


def _scalar(connection: sqlite3.Connection, sql: str, default: Any) -> Any:
    try:
        row = connection.execute(sql).fetchone()
        return row[0] if row else default
    except sqlite3.Error:
        return default


class ReadOnlyDatabase:
    """A guarded read-only handle to one SQLite file."""

    def __init__(
        self,
        path: str | os.PathLike[str],
        *,
        timeout_s: float = 15.0,
        max_rows: int = 5000,
        max_bytes: int = 64 * 1024 * 1024,
        cancel_event: Any = None,
        progress_callback: Callable[[int], None] | None = None,
    ) -> None:
        self.path = Path(path).resolve()
        self.timeout_s = max(1.0, float(timeout_s))
        self.max_rows = max(1, int(max_rows))
        self.max_bytes = max(4096, int(max_bytes))
        self._cancel_event = cancel_event
        self._progress_callback = progress_callback
        self._started = 0.0
        self._connection: sqlite3.Connection | None = None
        self._denied: list[str] = []

    # -------------------------------------------------------------- lifecycle
    def open(self) -> ReadOnlyDatabase:
        if self._connection is not None:
            return self
        uri = f"{self.path.as_uri()}?mode=ro"
        connection = sqlite3.connect(uri, uri=True, timeout=5.0, check_same_thread=False)
        connection.row_factory = None
        connection.execute("PRAGMA query_only=ON")
        connection.execute("PRAGMA trusted_schema=OFF")
        connection.set_authorizer(self._authorizer)
        connection.set_progress_handler(self._progress, 2000)
        self._connection = connection
        return self

    @property
    def connection(self) -> sqlite3.Connection:
        if self._connection is None:
            return self.open()._connection  # type: ignore[return-value]
        return self._connection

    def close(self) -> None:
        if self._connection is not None:
            try:
                self._connection.set_progress_handler(None, 0)
                self._connection.close()
            finally:
                self._connection = None

    def __enter__(self) -> ReadOnlyDatabase:
        return self.open()

    def __exit__(self, *exc_info) -> None:
        self.close()

    # -------------------------------------------------------------- authorizer
    def _authorizer(self, action: int, arg1: str | None, arg2: str | None, dbname: str | None, trigger: str | None) -> int:
        if action == sqlite3.SQLITE_PRAGMA:
            name = (arg1 or "").lower()
            if name in READ_ONLY_PRAGMAS:
                return sqlite3.SQLITE_OK
            self._denied.append(f"PRAGMA {arg1}")
            return sqlite3.SQLITE_DENY
        if action == sqlite3.SQLITE_FUNCTION:
            name = (arg1 or "").lower()
            if name in DANGEROUS_FUNCTIONS:
                self._denied.append(f"function {arg1}")
                return sqlite3.SQLITE_DENY
            # Table-valued pragma functions (``pragma_*``) can *set* a pragma when
            # given arguments (e.g. pragma_cache_size(5000)).  Only the names that
            # correspond to a read-only PRAGMA are permitted.
            if name.startswith("pragma_") and name[len("pragma_"):] not in READ_ONLY_PRAGMAS:
                self._denied.append(f"function {arg1}")
                return sqlite3.SQLITE_DENY
            return sqlite3.SQLITE_OK
        if action in ALLOWED_ACTIONS:
            return sqlite3.SQLITE_OK
        label = WRITE_ACTIONS.get(action, f"opcode {action}")
        self._denied.append(str(label))
        return sqlite3.SQLITE_DENY

    @property
    def denied_operations(self) -> list[str]:
        return list(self._denied)

    # ---------------------------------------------------------------- progress
    def _progress(self) -> int:
        if self._cancel_event is not None and self._cancel_event.is_set():
            return 1
        if self._progress_callback is not None:
            try:
                self._progress_callback(1)
            except Exception:
                pass
        if self._started and (time.monotonic() - self._started) > self.timeout_s:
            return 1
        return 0

    # -------------------------------------------------------------- execution
    def execute(self, sql: str) -> tuple[list[str], list[tuple[Any, ...]], bool, float]:
        """Run one read-only statement, returning columns, rows, truncation, elapsed ms."""

        statement = sql.strip()
        if not statement:
            raise UnsafeQueryError("The query is empty.")
        if "\x00" in statement:
            raise UnsafeQueryError("The query contains a NUL byte.")

        connection = self.connection
        denials_before = len(self._denied)
        self._started = time.monotonic()
        start = time.perf_counter()
        try:
            cursor = connection.execute(statement)
            columns = [description[0] for description in (cursor.description or [])]
            if not columns:
                return [], [], False, (time.perf_counter() - start) * 1000.0
            rows = cursor.fetchmany(self.max_rows + 1)
        except sqlite3.ProgrammingError as exc:
            # sqlite3 refuses "SELECT 1; DROP TABLE t" with ProgrammingError,
            # which is not a DatabaseError; present it as a guard refusal.
            if "one statement at a time" in str(exc):
                raise UnsafeQueryError(
                    "Only one statement can run at a time. NEXUS is a read-only workspace."
                ) from exc
            raise
        except sqlite3.DatabaseError as exc:
            elapsed = (time.perf_counter() - start) * 1000.0
            if _is_interrupt(exc):
                if self._cancel_event is not None and self._cancel_event.is_set():
                    raise QueryCancelledError("Query cancelled.") from exc
                raise QueryTimeoutError(
                    f"Query exceeded the {self.timeout_s:.0f}s execution budget and was interrupted."
                ) from exc
            message = str(exc)
            lowered = message.lower()
            if any(
                token in lowered
                for token in ("not authorized", "prohibited", "authorization denied", "readonly database")
            ):
                # Report only what this statement triggered; earlier denials stay in the
                # audit list but must not be attributed to the current query.
                triggered = self._denied[denials_before:]
                if not triggered:
                    # SQLite itself refused the statement before the authorizer ran
                    # (for example a disabled load_extension call). Name the offending
                    # function as well so the denial is still statement-specific.
                    self._denied.append("blocked by SQLite authorization")
                    for name in sorted(DANGEROUS_FUNCTIONS):
                        if re.search(rf"\b{re.escape(name)}\s*\(", statement, re.IGNORECASE):
                            self._denied.append(f"function {name}")
                    triggered = self._denied[denials_before:]
                denied = ", ".join(sorted(set(triggered))) or "unsafe or write operation"
                operation = _statement_operation(statement)
                redundant = not operation or operation.lower() in denied.lower()
                detail = denied if redundant else f"{operation} → {denied}"
                raise UnsafeQueryError(
                    f"Blocked by the read-only guard ({detail}). NEXUS only runs SELECT statements."
                ) from exc
            raise
        finally:
            self._started = 0.0
        elapsed = (time.perf_counter() - start) * 1000.0
        truncated = len(rows) > self.max_rows
        if truncated:
            rows = rows[: self.max_rows]
        # Byte budget: a single row may be far larger than the row cap allows.
        kept: list[tuple[Any, ...]] = []
        used = 0
        for row in rows:
            size = _row_bytes(row)
            if kept and used + size > self.max_bytes:
                truncated = True
                break
            used += size
            kept.append(tuple(row))
        return columns, kept, truncated, elapsed

    def fetch_tables(self) -> list[str]:
        rows = self.connection.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
        ).fetchall()
        return [str(row[0]) for row in rows]

    def count_rows(self, table: str) -> int:
        return int(self.connection.execute(f'SELECT COUNT(*) FROM "{table.replace(chr(34), chr(34) * 2)}"').fetchone()[0])


_COMMAND_KEYWORDS = (
    "VACUUM", "ANALYZE", "REINDEX", "ATTACH", "DETACH", "BEGIN", "COMMIT", "ROLLBACK",
    "SAVEPOINT", "RELEASE", "CREATE", "DROP", "ALTER", "INSERT", "UPDATE", "DELETE",
    "REPLACE", "WITH", "PRAGMA", "EXPLAIN", "SELECT",
)


def _statement_keyword(sql: str) -> str:
    """Leading keyword of a statement, used to make denials self-explanatory."""

    head = (sql or "").lstrip()[:16].upper()
    for keyword in _COMMAND_KEYWORDS:
        if head.startswith(keyword):
            return keyword
    return ""


_DDL_FILLER = {"TEMP", "TEMPORARY", "UNIQUE", "VIRTUAL", "IF", "NOT", "EXISTS"}


def _statement_operation(sql: str) -> str:
    """Human-readable operation, e.g. ``CREATE TEMP TABLE`` or ``PRAGMA journal_mode``.

    SQLite's authorizer reports the low-level opcode that fired first (a
    ``CREATE TABLE`` also inserts a row into ``sqlite_master``), so the statement
    itself is the accurate label for a denial message.
    """

    tokens = re.findall(r"[A-Za-z_]+", (sql or "").strip()[:80].upper())
    if not tokens:
        return ""
    first = tokens[0]
    if first == "CREATE":
        rest = [token for token in tokens[1:4] if token not in _DDL_FILLER]
        temporary = any(token in ("TEMP", "TEMPORARY") for token in tokens[1:4])
        if not rest:
            return "CREATE"
        return ("CREATE TEMP " if temporary else "CREATE ") + rest[0]
    if first == "DROP":
        rest = [token for token in tokens[1:4] if token not in _DDL_FILLER]
        return "DROP " + rest[0] if rest else "DROP"
    if first == "ALTER":
        return "ALTER TABLE" if "TABLE" in tokens else "ALTER"
    if first == "PRAGMA":
        return "PRAGMA " + tokens[1].lower() if len(tokens) > 1 else "PRAGMA"
    return first


def _row_bytes(row: tuple[Any, ...]) -> int:
    """Conservative in-memory size of one result row."""

    total = 0
    for value in row:
        if value is None:
            total += 8
        elif isinstance(value, (bytes, bytearray)):
            total += len(value) + 33
        elif isinstance(value, str):
            total += len(value.encode("utf-8", "replace")) + 49
        elif isinstance(value, (int, float)):
            total += 24
        else:  # pragma: no cover - SQLite only returns scalar types
            total += len(str(value)) + 49
    return total


def _is_interrupt(exc: sqlite3.DatabaseError) -> bool:
    return "interrupted" in str(exc).lower()


def guard_summary() -> dict[str, Any]:
    """Description of the active controls, shown in the Settings screen."""

    return {
        "uri_mode": "file:<path>?mode=ro",
        "connection_pragmas": ["query_only=ON", "trusted_schema=OFF"],
        "authorizer": "deny-by-default, allow SELECT/READ/read-only PRAGMA/safe functions",
        "denied_write_actions": sorted(WRITE_ACTIONS.values()),
        "denied_functions": sorted(DANGEROUS_FUNCTIONS),
        "allowed_pragmas": sorted(READ_ONLY_PRAGMAS),
        "row_cap": "configurable (default 5000)",
        "byte_cap": "configurable (default 64 MiB per result set)",
        "timeout": "configurable (default 15 s)",
        "cancellation": "cooperative via progress handler",
    }


def open_read_only(path: str, *, timeout_s: float = 15, max_rows: int = 5000) -> ReadOnlyDatabase:
    return ReadOnlyDatabase(path, timeout_s=timeout_s, max_rows=max_rows).open()


def run_guarded(sql: str, path: str, *, timeout_s: float = 15, max_rows: int = 5000) -> list[dict[str, Any]]:
    """Convenience helper used by tests and the CLI."""

    with ReadOnlyDatabase(path, timeout_s=timeout_s, max_rows=max_rows) as database:
        columns, rows, _truncated, _elapsed = database.execute(sql)
    return [dict(zip(columns, row, strict=False)) for row in rows]
