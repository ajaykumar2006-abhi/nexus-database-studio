"""Offline natural-language assistant: generated SQL must match the real schema."""

from __future__ import annotations

from src.services.nl_assist import NaturalLanguageAssistant


def test_requires_schema():
    assistant = NaturalLanguageAssistant()
    result = assistant.explain("count rows in orders")
    assert not result.ok


def test_rejects_blank_question(schema):
    assistant = NaturalLanguageAssistant(schema)
    assert not assistant.explain("   ").ok


def test_lists_tables(schema):
    assistant = NaturalLanguageAssistant(schema)
    result = assistant.explain("list all tables")
    assert result.ok
    assert "sqlite_master" in result.sql
    assert result.rule == "list-tables"


def test_counts_rows(schema):
    assistant = NaturalLanguageAssistant(schema)
    result = assistant.explain("how many orders are there?")
    assert result.ok
    assert "COUNT(*)" in result.sql
    assert '"orders"' in result.sql


def test_describes_columns(schema):
    assistant = NaturalLanguageAssistant(schema)
    result = assistant.explain("columns of employees")
    assert result.ok
    assert result.sql.startswith("PRAGMA table_info")
    assert "employees" in result.sql


def test_top_n_by_column(schema):
    assistant = NaturalLanguageAssistant(schema)
    result = assistant.explain("top 5 products by unit_price")
    assert result.ok
    assert "ORDER BY" in result.sql
    assert "DESC" in result.sql
    assert "LIMIT 5" in result.sql
    assert result.rule == "top-n"


def test_aggregate(schema):
    assistant = NaturalLanguageAssistant(schema)
    result = assistant.explain("average total in orders")
    assert result.ok
    assert "AVG(" in result.sql


def test_group_by(schema):
    assistant = NaturalLanguageAssistant(schema)
    result = assistant.explain("orders per status")
    assert result.ok
    assert "GROUP BY" in result.sql
    assert "COUNT(*)" in result.sql


def test_duplicates(schema):
    assistant = NaturalLanguageAssistant(schema)
    result = assistant.explain("duplicates in customers email")
    assert result.ok
    assert "HAVING COUNT(*) > 1" in result.sql


def test_unknown_table_is_reported(schema):
    assistant = NaturalLanguageAssistant(schema)
    result = assistant.explain("show me the weather forecast")
    assert not result.ok
    assert "could not match a table" in result.explanation.lower()


def test_examples_use_real_tables(schema):
    assistant = NaturalLanguageAssistant(schema)
    examples = assistant.examples()
    assert examples
    assert all(isinstance(example, str) for example in examples)
    assert any("customers" in example for example in examples)


def test_generated_sql_passes_the_validator(schema):
    from src.services.query_service import validate_sql

    assistant = NaturalLanguageAssistant(schema)
    for question in [
        "show 10 rows from orders",
        "count rows in customers",
        "top 3 products by stock",
        "average total in orders",
        "columns of orders",
        "orders per channel",
        "list tables",
    ]:
        result = assistant.explain(question)
        assert result.ok, question
        validation = validate_sql(result.sql)
        assert validation.ok, (question, validation.message)
