"""SQL validation, formatting and guarded asynchronous execution.

Queries run on a short-lived worker thread so the editor stays responsive.  The
worker owns its own read-only connection; cancellation is cooperative through the
SQLite progress handler.
"""

from __future__ import annotations

import re
import threading
import time
import uuid
from typing import Any

import sqlglot
from PySide6.QtCore import QObject, Signal
from sqlglot import errors as sqlglot_errors

from ..core.logging_setup import get_logger
from ..core.models import QueryResult
from ..security.guard import (
    READ_ONLY_PRAGMAS,
    QueryCancelledError,
    QueryTimeoutError,
    ReadOnlyDatabase,
    UnsafeQueryError,
)

log = get_logger("query")

ALLOWED_ROOTS = {
    "select",
    "union",
    "intersect",
    "except",
    "with",
    "subquery",
    "explain",
    "values",
    "table",
}


class SqlValidation:
    """Result of a static validation pass."""

    __slots__ = ("ok", "message", "statement_type", "statements")

    def __init__(self, ok: bool, message: str, statement_type: str, statements: list[Any] | None = None) -> None:
        self.ok = ok
        self.message = message
        self.statement_type = statement_type
        self.statements = statements or []

    def __bool__(self) -> bool:
        return self.ok


def validate_sql(sql: str) -> SqlValidation:
    """Parse ``sql`` and require exactly one read-only statement.

    This is a *usability* check (it produces good error messages and rejects
    obvious mistakes early).  Enforcement lives in the authorizer inside
    :mod:`src.security.guard`, never in this function alone.
    """

    text = (sql or "").strip()
    if not text:
        return SqlValidation(False, "The editor is empty. Write a SELECT statement to run.", "none")
    try:
        statements = [statement for statement in sqlglot.parse(text, read="sqlite") if statement is not None]
    except sqlglot_errors.ParseError as exc:
        return SqlValidation(False, f"SQL syntax error: {exc}", "unknown")
    except Exception as exc:  # pragma: no cover - defensive
        return SqlValidation(False, f"Could not parse SQL: {exc}", "unknown")
    if not statements:
        return SqlValidation(False, "No SQL statement found.", "none")
    if len(statements) > 1:
        return SqlValidation(
            False,
            "Only one statement can run at a time. Select the statement you want and run it again.",
            "multiple",
        )
    statement = statements[0]
    root = statement.key
    if root == "pragma":
        match = re.match(r"\s*pragma\s+(?:[\w\"\[\].]+\s*\.\s*)?([A-Za-z_]+)", text, re.IGNORECASE)
        name = (match.group(1) if match else "").lower()
        if name in READ_ONLY_PRAGMAS and name != "writable_schema":
            return SqlValidation(True, "Read-only introspection pragma.", "pragma", statements)
        return SqlValidation(
            False,
            f"PRAGMA {name or '(unknown)'} is blocked. NEXUS only allows schema-inspection pragmas "
            f"such as table_info, index_list and foreign_key_list.",
            "pragma",
            statements,
        )
    if root == "command":
        if re.match(r"\s*explain\b", text, re.IGNORECASE) and re.search(
            r"\b(select|with|values)\b", text, re.IGNORECASE
        ):
            return SqlValidation(True, "Read-only query plan.", "explain", statements)
        return SqlValidation(False, "Unsupported SQLite command.", "command", statements)
    if root not in ALLOWED_ROOTS:
        return SqlValidation(
            False,
            f"{root.upper()} statements are blocked. NEXUS runs read-only SELECT queries only.",
            root,
        )
    if root == "explain":
        target = statement.this.key if statement.this is not None else "select"
        if target not in ("select", "with", "union"):
            return SqlValidation(False, "Only EXPLAIN SELECT is permitted.", "explain")
        root = "explain"
    return SqlValidation(True, "Statement is valid and read-only.", root, statements)


def format_sql(sql: str) -> str:
    """Pretty-print SQL with sqlglot, falling back to the original text."""

    text = (sql or "").strip().rstrip(";")
    if not text:
        return ""
    try:
        formatted = sqlglot.transpile(text, read="sqlite", write="sqlite", pretty=True)[0]
        return formatted + ";"
    except Exception:
        return text + ";"


def statement_type(sql: str) -> str:
    validation = validate_sql(sql)
    return validation.statement_type if validation.ok else "invalid"


class QueryService(QObject):
    """Runs validated read-only queries off the GUI thread."""

    startedQuery = Signal(str)
    resultReady = Signal(object, str)
    queryFailed = Signal(str, str)
    cancelled = Signal(str)

    def __init__(self, settings, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._settings = settings
        self._lock = threading.Lock()
        self._cancel_events: dict[str, threading.Event] = {}
        self._threads: list[threading.Thread] = []
        self._active = 0

    @property
    def active(self) -> int:
        with self._lock:
            return self._active

    def submit(self, path: str, sql: str, *, request_id: str | None = None) -> str:
        request_id = request_id or uuid.uuid4().hex[:10]
        validation = validate_sql(sql)
        if not validation.ok:
            self.queryFailed.emit(validation.message, request_id)
            return request_id
        cancel_event = threading.Event()
        with self._lock:
            self._cancel_events[request_id] = cancel_event
            self._active += 1
        max_rows = int(self._settings.get("max_rows", 5000))
        timeout = float(self._settings.get("query_timeout_s", 15))
        thread = threading.Thread(
            target=self._execute,
            args=(path, sql, request_id, cancel_event, max_rows, timeout),
            name=f"nexus-query-{request_id}",
            daemon=True,
        )
        with self._lock:
            self._threads = [t for t in self._threads if t.is_alive()] + [thread]
        self.startedQuery.emit(request_id)
        thread.start()
        return request_id

    def cancel(self, request_id: str | None = None) -> None:
        with self._lock:
            if request_id is None:
                events = list(self._cancel_events.values())
            else:
                events = [self._cancel_events[request_id]] if request_id in self._cancel_events else []
        for event in events:
            event.set()

    def _execute(
        self,
        path: str,
        sql: str,
        request_id: str,
        cancel_event: threading.Event,
        max_rows: int,
        timeout: float,
    ) -> None:
        started = time.perf_counter()
        try:
            with ReadOnlyDatabase(
                path, timeout_s=timeout, max_rows=max_rows, cancel_event=cancel_event
            ) as database:
                columns, rows, truncated, elapsed_ms = database.execute(sql)
                validation = validate_sql(sql)
                notices = []
                if truncated:
                    notices.append(
                        f"Result limited to {max_rows:,} rows (the configured row cap). "
                        "Add a LIMIT or raise the cap in Settings."
                    )
                if not rows and not columns:
                    notices.append("Statement produced no tabular result.")
                result = QueryResult(
                    columns=columns,
                    rows=rows,
                    elapsed_ms=elapsed_ms,
                    truncated=truncated,
                    statement_type=validation.statement_type,
                    row_count=len(rows),
                    notices=notices,
                )
            self.resultReady.emit(result, request_id)
        except QueryCancelledError:
            self.cancelled.emit(request_id)
        except QueryTimeoutError as exc:
            self.queryFailed.emit(str(exc), request_id)
        except UnsafeQueryError as exc:
            self.queryFailed.emit(str(exc), request_id)
        except Exception as exc:
            log.warning("query failed after %.0f ms: %s", (time.perf_counter() - started) * 1000, exc)
            self.queryFailed.emit(f"SQLite error: {exc}", request_id)
        finally:
            with self._lock:
                self._cancel_events.pop(request_id, None)
                self._active = max(0, self._active - 1)
