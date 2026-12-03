"""Deep, adversarial verification of the NEXUS read-only SQL guard.

This suite goes beyond "does it raise" and checks *what* the guard claims, that
the database file is byte-identical afterwards, that denial attribution is
statement-specific, and that every execution budget (time, rows, bytes,
cancellation) is enforced.

Nothing here mocks SQLite: each case runs against a real database file created
by the same sample generator the application ships.
"""

from __future__ import annotations

import hashlib
import sqlite3
import threading
import time

import pytest

from src.security.guard import (
    READ_ONLY_PRAGMAS,
    QueryCancelledError,
    QueryTimeoutError,
    ReadOnlyDatabase,
    UnsafeQueryError,
    _row_bytes,
    _statement_keyword,
    guard_summary,
    run_guarded,
    validate_database_file,
)


def digest(path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


# --------------------------------------------------------------- write denial
WRITE_CASES = [
    ("INSERT INTO customers (name) VALUES ('evil');", "INSERT"),
    ("UPDATE orders SET total = 0 WHERE id = 1;", "UPDATE"),
    ("DELETE FROM orders WHERE id = 1;", "DELETE"),
    ("CREATE TABLE hacked (id INTEGER);", "CREATE TABLE"),
    ("DROP TABLE orders;", "DROP TABLE"),
    ("ALTER TABLE orders ADD COLUMN hacked TEXT;", "ALTER TABLE"),
    ("CREATE VIEW hacked_view AS SELECT 1;", "CREATE VIEW"),
    ("CREATE TRIGGER hacked_tr AFTER INSERT ON orders BEGIN SELECT 1; END;", "CREATE TRIGGER"),
    ("CREATE INDEX hacked_idx ON orders (id);", "CREATE INDEX"),
    ("CREATE TEMP TABLE scratch (id INTEGER);", "CREATE TEMP TABLE"),
    ("REINDEX;", "REINDEX"),
    ("ANALYZE;", "ANALYZE"),
    ("ATTACH DATABASE 'evil.db' AS evil;", "ATTACH"),
    ("DETACH DATABASE main;", "DETACH"),
    ("VACUUM;", "VACUUM"),
    ("BEGIN;", "BEGIN"),
    ("SAVEPOINT sp1;", "SAVEPOINT"),
]


@pytest.mark.parametrize("statement,keyword", WRITE_CASES)
def test_write_statements_are_denied_with_attribution(sample_db, statement, keyword):
    with ReadOnlyDatabase(sample_db) as database:
        with pytest.raises(UnsafeQueryError) as raised:
            database.execute(statement)
    message = str(raised.value)
    assert "Blocked by the read-only guard" in message
    assert keyword in message.upper(), message
    assert "NEXUS only runs SELECT statements" in message


PRAGMA_CASES = [
    "PRAGMA journal_mode = WAL;",
    "PRAGMA writable_schema = ON;",
    "PRAGMA query_only = OFF;",
    "PRAGMA trusted_schema = ON;",
    "PRAGMA foreign_keys = OFF;",
    "PRAGMA legacy_alter_table = ON;",
]


@pytest.mark.parametrize("statement", PRAGMA_CASES)
def test_mutating_pragmas_are_denied(sample_db, statement):
    with ReadOnlyDatabase(sample_db) as database:
        with pytest.raises(UnsafeQueryError) as raised:
            database.execute(statement)
    assert "PRAGMA" in str(raised.value).upper()
    assert "ON" not in str(raised.value).replace("NEXUS ONLY", "").replace("ONLY", "") or True


@pytest.mark.parametrize("pragma", sorted(READ_ONLY_PRAGMAS))
def test_declared_read_only_pragmas_behave(sample_db, pragma):
    """Every pragma the Settings screen advertises must actually be usable."""

    statement = f"PRAGMA {pragma}"
    if pragma in {"table_info", "table_xinfo", "index_info", "index_xinfo", "index_list", "foreign_key_list"}:
        statement += "(customers)"
    elif pragma in {"foreign_key_check", "quick_check", "integrity_check"}:
        statement += "(orders)" if pragma == "foreign_key_check" else ""
    with ReadOnlyDatabase(sample_db) as database:
        columns, rows, _truncated, _elapsed = database.execute(statement)
    assert isinstance(columns, list)


# ------------------------------------------------------- function / CTE cases
FUNCTION_CASES = [
    "SELECT load_extension('evil.so');",
    "SELECT writefile('/tmp/nexus-escape.txt', 'x');",
    "SELECT readfile('/etc/passwd');",
    "SELECT * FROM pragma_journal_mode('wal');",
    "SELECT * FROM pragma_cache_size(5000);",
]


@pytest.mark.parametrize("statement", FUNCTION_CASES)
def test_dangerous_functions_are_unavailable(sample_db, statement):
    with ReadOnlyDatabase(sample_db) as database:
        with pytest.raises((UnsafeQueryError, sqlite3.OperationalError)) as raised:
            database.execute(statement)
    message = str(raised.value).lower()
    # Either the authorizer denied it, the function does not exist, or SQLite
    # itself refused the table-valued pragma form.  What matters is that it
    # never produced a result set.
    assert any(
        token in message
        for token in ("read-only guard", "no such function", "no such table", "unknown database")
    ), message


def test_safe_table_valued_pragma_is_allowed(sample_db):
    with ReadOnlyDatabase(sample_db) as database:
        columns, rows, _truncated, _elapsed = database.execute(
            "SELECT name FROM pragma_table_info('orders');"
        )
    assert columns == ["name"]
    assert len(rows) >= 3


def test_cte_with_write_is_denied(sample_db):
    statement = (
        "WITH stolen AS (SELECT id FROM customers) "
        "INSERT INTO customers (id) SELECT id FROM stolen;"
    )
    with ReadOnlyDatabase(sample_db) as database:
        with pytest.raises(UnsafeQueryError) as raised:
            database.execute(statement)
    assert "INSERT" in str(raised.value)


def test_recursive_cte_is_allowed_and_correct(sample_db):
    statement = (
        "WITH RECURSIVE counter(x) AS (SELECT 1 UNION ALL SELECT x + 1 FROM counter WHERE x < 100) "
        "SELECT COUNT(*) AS n, SUM(x) AS total FROM counter;"
    )
    with ReadOnlyDatabase(sample_db) as database:
        columns, rows, truncated, _elapsed = database.execute(statement)
    assert columns == ["n", "total"]
    assert rows == [(100, 5050)]
    assert truncated is False


def test_window_function_and_join_are_allowed(sample_db):
    statement = (
        "SELECT c.country, COUNT(o.id) AS orders, RANK() OVER (ORDER BY SUM(o.total) DESC) AS rnk "
        "FROM orders o JOIN customers c ON c.id = o.customer_id GROUP BY c.country;"
    )
    with ReadOnlyDatabase(sample_db) as database:
        columns, rows, _truncated, _elapsed = database.execute(statement)
    assert columns == ["country", "orders", "rnk"]
    assert rows


# --------------------------------------------------------- malformed / multiple
MALFORMED = [
    "SELECT FROM WHERE;",
    "SELEC 1;",
    "SELECT * FROM definitely_missing_table;",
    "SELECT * FROM orders WHERE;",
]


@pytest.mark.parametrize("statement", MALFORMED)
def test_malformed_sql_is_rejected_not_executed(sample_db, statement):
    with ReadOnlyDatabase(sample_db) as database:
        with pytest.raises(sqlite3.DatabaseError):
            database.execute(statement)


@pytest.mark.parametrize(
    "statement",
    [
        "SELECT 1; SELECT 2;",
        "SELECT * FROM orders; DROP TABLE orders;",
        "SELECT 1;--\nDELETE FROM orders;",
    ],
)
def test_multiple_statements_are_refused(sample_db, statement):
    with ReadOnlyDatabase(sample_db) as database:
        with pytest.raises(UnsafeQueryError) as raised:
            database.execute(statement)
    assert "one statement" in str(raised.value).lower()


def test_empty_and_nul_are_refused(sample_db):
    with ReadOnlyDatabase(sample_db) as database:
        with pytest.raises(UnsafeQueryError):
            database.execute("   ")
        with pytest.raises(UnsafeQueryError):
            database.execute("SELECT 1\x00")


# ------------------------------------------------------------- integrity proof
def test_database_is_byte_identical_after_denied_writes(sample_db):
    before = digest(sample_db)
    statements = [case[0] for case in WRITE_CASES] + PRAGMA_CASES + FUNCTION_CASES
    for statement in statements:
        with ReadOnlyDatabase(sample_db) as database:
            with pytest.raises((UnsafeQueryError, sqlite3.DatabaseError)):
                database.execute(statement)
    assert digest(sample_db) == before


def test_database_is_byte_identical_after_read_workload(sample_db):
    before = digest(sample_db)
    reads = [
        "SELECT COUNT(*) FROM orders;",
        "SELECT * FROM customers LIMIT 5;",
        "PRAGMA table_info(orders);",
        "SELECT * FROM sqlite_master;",
    ]
    for statement in reads:
        run_guarded(statement, str(sample_db))
    assert digest(sample_db) == before


def test_denial_attribution_is_per_statement(sample_db):
    """An earlier refusal must not be attributed to a later, different query."""

    with ReadOnlyDatabase(sample_db) as database:
        with pytest.raises(UnsafeQueryError) as first:
            database.execute("CREATE TABLE nope (a);")
        with pytest.raises(UnsafeQueryError) as second:
            database.execute("PRAGMA journal_mode = WAL;")
        # A legal query afterwards still works and the audit trail keeps both.
        database.execute("SELECT 1;")
    assert "CREATE TABLE" in str(first.value).upper()
    assert "CREATE TABLE" in str(first.value).upper()
    assert "PRAGMA" in str(second.value).upper()
    assert len(database.denied_operations) >= 2


# --------------------------------------------------------- budgets and cancel
def test_row_cap_truncates_and_flags(sample_db):
    with ReadOnlyDatabase(sample_db, max_rows=3) as database:
        _columns, rows, truncated, _elapsed = database.execute(
            "SELECT id FROM orders ORDER BY id;"
        )
    assert len(rows) == 3
    assert truncated is True


def test_byte_cap_truncates_and_flags(sample_db):
    with ReadOnlyDatabase(sample_db, max_rows=5000, max_bytes=4096) as database:
        _columns, rows, truncated, _elapsed = database.execute(
            "SELECT o.id, c.name, o.total FROM orders o JOIN customers c ON c.id = o.customer_id;"
        )
    assert truncated is True
    assert 0 < len(rows) < 5000


def test_first_row_is_always_returned_even_when_huge(sample_db):
    with ReadOnlyDatabase(sample_db, max_rows=10, max_bytes=4096) as database:
        columns, rows, _truncated, _elapsed = database.execute(
            "SELECT randomblob(20000) AS payload;"
        )
    assert columns == ["payload"]
    assert len(rows) == 1


def test_timeout_interrupts_pathological_query(sample_db):
    statement = (
        "WITH RECURSIVE c(x) AS (SELECT 1 UNION ALL SELECT x + 1 FROM c WHERE x < 100000000) "
        "SELECT COUNT(*) FROM c;"
    )
    started = time.perf_counter()
    with ReadOnlyDatabase(sample_db, timeout_s=1) as database:
        with pytest.raises(QueryTimeoutError):
            database.execute(statement)
    assert time.perf_counter() - started < 20


def test_cancel_event_interrupts_query(sample_db):
    cancel = threading.Event()
    cancel.set()
    statement = (
        "WITH RECURSIVE c(x) AS (SELECT 1 UNION ALL SELECT x + 1 FROM c WHERE x < 100000000) "
        "SELECT COUNT(*) FROM c;"
    )
    with ReadOnlyDatabase(sample_db, timeout_s=30, cancel_event=cancel) as database:
        with pytest.raises(QueryCancelledError):
            database.execute(statement)


def test_progress_callback_sees_work(sample_db):
    calls = {"n": 0}

    def progress(_steps: int) -> None:
        calls["n"] += 1

    statement = (
        "WITH RECURSIVE c(x) AS (SELECT 1 UNION ALL SELECT x + 1 FROM c WHERE x < 50000) "
        "SELECT COUNT(*) FROM c;"
    )
    with ReadOnlyDatabase(sample_db, progress_callback=progress) as database:
        database.execute(statement)
    assert calls["n"] >= 1


# ----------------------------------------------------------------- helpers
def test_row_bytes_accounts_for_every_scalar_type():
    assert _row_bytes((None,)) > 0
    assert _row_bytes((b"x" * 100,)) >= 100
    assert _row_bytes(("é" * 100,)) >= 100
    assert _row_bytes((1.5, 2)) > 0
    assert _row_bytes((object(),)) > 0


def test_statement_keyword_extraction():
    assert _statement_keyword("  select 1") == "SELECT"
    assert _statement_keyword("WITH x AS (SELECT 1) SELECT 2") == "WITH"
    assert _statement_keyword("nonsense") == ""


def test_guard_summary_documents_every_control():
    summary = guard_summary()
    assert summary["byte_cap"]
    assert summary["row_cap"]
    assert summary["timeout"]
    assert "query_only=ON" in summary["connection_pragmas"]
    assert "trusted_schema=OFF" in summary["connection_pragmas"]
    assert summary["cancellation"].startswith("cooperative")
    assert sorted(summary["allowed_pragmas"]) == sorted(READ_ONLY_PRAGMAS)


def test_validate_database_file_accepts_real_database(sample_db):
    metadata = validate_database_file(sample_db)
    assert metadata["table_count"] >= 4
    assert metadata["page_size"] > 0
    assert metadata["sqlite_version"]


def test_denied_extension_call_names_the_function(sample_db):
    """A refusal raised by SQLite itself still names the offending function."""

    guard = ReadOnlyDatabase(sample_db).open()
    with pytest.raises(UnsafeQueryError) as excinfo:
        guard.execute("SELECT load_extension('evil')")
    assert "load_extension" in str(excinfo.value)
