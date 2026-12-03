"""SQL validation, formatting and asynchronous guarded execution."""

from __future__ import annotations

import pytest

from src.services.query_service import QueryService, format_sql, validate_sql


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT 1;",
        "SELECT * FROM orders LIMIT 10;",
        "WITH recent AS (SELECT * FROM orders LIMIT 5) SELECT COUNT(*) FROM recent;",
        "SELECT id FROM orders UNION SELECT id FROM customers;",
        'PRAGMA table_info("orders");',
        "EXPLAIN QUERY PLAN SELECT * FROM orders;",
    ],
)
def test_validate_accepts_read_only(sql):
    result = validate_sql(sql)
    assert result.ok, result.message


@pytest.mark.parametrize(
    "sql",
    [
        "",
        "INSERT INTO orders (id) VALUES (1);",
        "UPDATE orders SET total = 0;",
        "DELETE FROM orders;",
        "DROP TABLE orders;",
        "CREATE TABLE t (id INTEGER);",
        "ATTACH DATABASE 'x.db' AS x;",
        "PRAGMA journal_mode = WAL;",
        "PRAGMA writable_schema = ON;",
        "SELECT 1; SELECT 2;",
        "SELEC broken;",
        "EXPLAIN DELETE FROM orders;",
    ],
)
def test_validate_rejects_everything_else(sql):
    result = validate_sql(sql)
    assert not result.ok
    assert result.message


def test_validation_reports_statement_type():
    assert validate_sql("SELECT 1;").statement_type == "select"
    assert validate_sql('PRAGMA table_info("orders");').statement_type == "pragma"
    assert validate_sql("EXPLAIN QUERY PLAN SELECT 1;").statement_type == "explain"


def test_format_sql_pretty_prints():
    formatted = format_sql("select id,total from orders where total>100 order by total desc")
    assert "SELECT" in formatted
    assert "\n" in formatted
    assert formatted.endswith(";")


def test_format_sql_handles_empty_and_broken():
    assert format_sql("") == ""
    assert format_sql("select from where") .endswith(";")


def test_submit_success_emits_result(application, pump, settings, sample_db):
    service = QueryService(settings)
    results: list = []
    failures: list[str] = []
    service.resultReady.connect(lambda result, _rid: results.append(result))
    service.queryFailed.connect(lambda message, _rid: failures.append(message))

    service.submit(str(sample_db), "SELECT COUNT(*) AS total FROM orders;")
    assert pump(lambda: bool(results) or bool(failures))

    assert not failures
    result = results[0]
    assert result.columns == ["total"]
    assert result.rows == [(900,)]
    assert result.row_count == 1
    assert result.statement_type == "select"


def test_submit_rejects_writes_without_running(application, pump, settings, sample_db):
    service = QueryService(settings)
    failures: list[str] = []
    service.queryFailed.connect(lambda message, _rid: failures.append(message))
    service.submit(str(sample_db), "DELETE FROM orders;")
    assert failures
    assert "blocked" in failures[0].lower()


def test_submit_reports_sqlite_errors(application, pump, settings, sample_db):
    service = QueryService(settings)
    failures: list[str] = []
    service.queryFailed.connect(lambda message, _rid: failures.append(message))
    service.submit(str(sample_db), "SELECT not_a_column FROM orders;")
    assert pump(lambda: bool(failures))
    assert "SQLite error" in failures[0]


def test_submit_respects_row_cap_and_notices(application, pump, settings, sample_db):
    settings.set("max_rows", 25)
    service = QueryService(settings)
    results: list = []
    service.resultReady.connect(lambda result, _rid: results.append(result))
    service.submit(str(sample_db), "SELECT id FROM orders ORDER BY id;")
    assert pump(lambda: bool(results))
    result = results[0]
    assert result.row_count == 25
    assert result.truncated is True
    assert any("row cap" in notice.lower() for notice in result.notices)


def test_cancel_stops_a_long_query(application, pump, settings, sample_db):
    service = QueryService(settings)
    cancelled: list[str] = []
    service.cancelled.connect(lambda rid: cancelled.append(rid))

    long_sql = "WITH RECURSIVE c(x) AS (VALUES(0) UNION ALL SELECT x + 1 FROM c) SELECT sum(x) FROM c;"
    request_id = service.submit(str(sample_db), long_sql)
    service.cancel(request_id)
    assert pump(lambda: bool(cancelled), timeout=10)
    assert cancelled == [request_id]
