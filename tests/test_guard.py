"""Adversarial tests for the read-only SQLite guard."""

from __future__ import annotations

import hashlib
import sqlite3
import threading

import pytest

from src.security.guard import (
    DatabaseValidationError,
    QueryCancelledError,
    QueryTimeoutError,
    ReadOnlyDatabase,
    UnsafeQueryError,
    guard_summary,
    run_guarded,
    validate_database_file,
)

WRITE_STATEMENTS = [
    "DELETE FROM orders WHERE id = 1;",
    "UPDATE orders SET total = 0 WHERE id = 1;",
    "INSERT INTO customers (name) VALUES ('evil');",
    "CREATE TABLE hacked (id INTEGER);",
    "DROP TABLE orders;",
    "ALTER TABLE orders ADD COLUMN hacked TEXT;",
    "CREATE INDEX hacked_idx ON orders (id);",
    "VACUUM;",
    "REINDEX;",
    "ATTACH DATABASE 'other.db' AS other;",
    "DETACH DATABASE main;",
    "PRAGMA journal_mode = WAL;",
    "PRAGMA writable_schema = ON;",
    "SELECT load_extension('evil.so');",
]


def file_digest(path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_select_returns_rows(sample_db):
    with ReadOnlyDatabase(sample_db) as database:
        columns, rows, truncated, elapsed = database.execute("SELECT COUNT(*) AS n FROM orders;")
    assert columns == ["n"]
    assert rows[0][0] > 0
    assert truncated is False
    assert elapsed >= 0.0


@pytest.mark.parametrize("statement", WRITE_STATEMENTS)
def test_guard_blocks_unsafe_statement(sample_db, statement):
    with ReadOnlyDatabase(sample_db) as database:
        with pytest.raises(UnsafeQueryError):
            database.execute(statement)


def test_denials_are_recorded_for_write_statements(sample_db):
    with ReadOnlyDatabase(sample_db) as database:
        with pytest.raises(UnsafeQueryError):
            database.execute("DELETE FROM orders;")
        assert "DELETE" in database.denied_operations


def test_writefile_is_unavailable_or_blocked(sample_db, tmp_path):
    target = tmp_path / "evil.txt"
    with ReadOnlyDatabase(sample_db) as database:
        with pytest.raises(sqlite3.DatabaseError):
            database.execute(f"SELECT writefile('{target}', 'x');")
    assert not target.exists()


def test_guard_leaves_database_byte_identical(sample_db):
    before = file_digest(sample_db)
    for statement in WRITE_STATEMENTS:
        with ReadOnlyDatabase(sample_db) as database:
            with pytest.raises(UnsafeQueryError):
                database.execute(statement)
    with ReadOnlyDatabase(sample_db) as database:
        database.execute("SELECT * FROM customers LIMIT 5;")
    assert file_digest(sample_db) == before


def test_row_cap_truncates_results(sample_db):
    with ReadOnlyDatabase(sample_db, max_rows=7) as database:
        _columns, rows, truncated, _elapsed = database.execute("SELECT id FROM orders ORDER BY id;")
    assert truncated is True
    assert len(rows) == 7


def test_empty_and_nul_statements_rejected(sample_db):
    with ReadOnlyDatabase(sample_db) as database:
        with pytest.raises(UnsafeQueryError):
            database.execute("   ")
        with pytest.raises(UnsafeQueryError):
            database.execute("SELECT 1;\x00DROP TABLE orders;")


def test_timeout_interrupts_long_query(sample_db):
    sql = "WITH RECURSIVE c(x) AS (VALUES(0) UNION ALL SELECT x + 1 FROM c) SELECT sum(x) FROM c;"
    with ReadOnlyDatabase(sample_db, timeout_s=1) as database:
        with pytest.raises(QueryTimeoutError):
            database.execute(sql)


def test_cancel_event_interrupts_query(sample_db):
    cancel = threading.Event()
    cancel.set()
    sql = "WITH RECURSIVE c(x) AS (VALUES(0) UNION ALL SELECT x + 1 FROM c) SELECT sum(x) FROM c;"
    with ReadOnlyDatabase(sample_db, timeout_s=30, cancel_event=cancel) as database:
        with pytest.raises(QueryCancelledError):
            database.execute(sql)


def test_sql_error_is_propagated(sample_db):
    with ReadOnlyDatabase(sample_db) as database:
        with pytest.raises(sqlite3.OperationalError):
            database.execute("SELECT missing_column FROM orders;")


def test_read_only_pragmas_are_allowed(sample_db):
    with ReadOnlyDatabase(sample_db) as database:
        columns, rows, _truncated, _elapsed = database.execute("PRAGMA table_info(orders);")
    assert columns
    names = [row[1] for row in rows]
    assert "total" in names
    assert "customer_id" in names


def test_validate_database_file_rejects_text(tmp_path):
    fake = tmp_path / "not-a-database.db"
    fake.write_text("this is definitely not sqlite", encoding="utf-8")
    with pytest.raises(DatabaseValidationError):
        validate_database_file(fake)


def test_validate_database_file_rejects_missing(tmp_path):
    with pytest.raises(DatabaseValidationError):
        validate_database_file(tmp_path / "missing.db")


def test_validate_database_file_returns_metadata(sample_db):
    info = validate_database_file(sample_db)
    assert info["table_count"] >= 5
    assert info["page_size"] > 0
    assert info["path"].endswith(".db")


def test_run_guarded_returns_dicts(sample_db):
    rows = run_guarded("SELECT id, name FROM customers ORDER BY id LIMIT 3;", str(sample_db))
    assert len(rows) == 3
    assert set(rows[0]) == {"id", "name"}


def test_guard_summary_lists_controls():
    summary = guard_summary()
    assert "mode=ro" in summary["uri_mode"]
    assert "query_only=ON" in summary["connection_pragmas"]
    assert "DELETE" in summary["denied_write_actions"]
    assert "load_extension" in summary["denied_functions"]


def test_validate_rejects_directory(tmp_path):
    with pytest.raises(DatabaseValidationError, match="Not a regular file"):
        validate_database_file(tmp_path)


def test_validate_rejects_tiny_file(tmp_path):
    tiny = tmp_path / "tiny.db"
    tiny.write_bytes(b"SQLite format 3\x00")
    with pytest.raises(DatabaseValidationError, match="too small"):
        validate_database_file(tiny)


def test_validate_rejects_corrupt_database(tmp_path):
    broken = tmp_path / "broken.db"
    broken.write_bytes(b"SQLite format 3\x00" + b"\x00" * 2048)
    with pytest.raises(DatabaseValidationError, match="malformed|integrity|refused"):
        validate_database_file(broken)


def test_open_is_idempotent_and_close_is_safe(sample_db):
    database = ReadOnlyDatabase(sample_db)
    connection = database.connection  # lazily opens
    assert connection is not None
    assert database.open() is database
    assert database.open().connection is connection
    database.close()
    database.close()  # second close is a no-op


def test_progress_callback_failures_do_not_break_queries(sample_db):
    def boom(_steps: int) -> None:
        raise RuntimeError("callback failure is swallowed")

    with ReadOnlyDatabase(sample_db, progress_callback=boom) as database:
        _columns, rows, _truncated, _elapsed = database.execute("SELECT COUNT(*) FROM orders;")
    assert rows[0][0] > 0


def test_denied_pragma_and_function_are_recorded(sample_db):
    with ReadOnlyDatabase(sample_db) as database:
        with pytest.raises(UnsafeQueryError):
            database.execute("PRAGMA journal_mode = DELETE;")
        with pytest.raises(UnsafeQueryError, match="read-only guard"):
            database.execute("SELECT load_extension('nope.so');")
        denied = database.denied_operations
    assert any("journal" in entry.lower() for entry in denied)
    assert len(denied) >= 2  # the second refusal is recorded, not hidden behind the first


def test_helpers_list_tables_count_rows_and_run_dicts(sample_db):
    from src.security.guard import open_read_only

    database = open_read_only(str(sample_db))
    try:
        assert "orders" in database.fetch_tables()
        assert database.count_rows("orders") > 0
    finally:
        database.close()
    rows = run_guarded("SELECT 1 AS one;", str(sample_db))
    assert rows == [{"one": 1}]
